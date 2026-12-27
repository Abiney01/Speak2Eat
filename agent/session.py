"""Speak2EatAgent tool definitions and LiveKit AgentSession wiring."""

import asyncio
import inspect
import logging
import re
import ssl
from collections.abc import AsyncGenerator, AsyncIterable, Awaitable, Callable
from typing import Any

import httpx
import openai as openai_sdk
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentSession,
    ChatContext,
    FlushSentinel,
    ModelSettings,
    TurnHandlingOptions,
    function_tool,
    llm,
    tokenize,
    tts,
)
from livekit.plugins import openai, silero
from pydantic import ValidationError

from backend_client import (
    fetch_item_pairings,
    fetch_last_order,
    fetch_past_orders,
    fetch_usual_order,
    parse_numeric_user_id,
)
from gate import (
    CheckoutState,
    ConfirmToken,
    render_cart_summary,
    summary_hash,
)
from guard import (
    detect_diet_conflict_in_request,
    looks_like_deferred_action,
    verify_spoken_reply,
)
from limits import AgentLimitsConfig
from memory import StructuredMemory  # noqa: F401
from prompts import build_prompt
from recommender import TasteProfile
from safety_phrases import DetectedSafetyPrefs, apply_detected_safety_prefs
from settings import get_agent_settings
from tools import FoodProvider, MockFoodProvider, ToolDispatcher

logger = logging.getLogger("speak2eat.agent")
_WORKER_SSL_CONTEXT = ssl.create_default_context()
FALLBACK_ERROR_LINE = (
    "Sorry, I ran into a snag processing that. Could you please try again?"
)
PROFILE_UNAVAILABLE_LINE = (
    "I couldn't load your saved dietary preferences and allergies right now, "
    "so I won't recommend or add dishes yet. Would you like me to retry?"
)
STALLED_SEARCH_RETRY_LINE = (
    "I couldn't finish checking that right now. Would you like me to try again?"
)
_SENTENCE_END_RE = re.compile(r"[.!?\n]")
_OPENING_CHECK_MAX_CHARS = 120
DEFAULT_TOOL_TIMEOUT_SECONDS = 8.0

INITIAL_DISH_KEYWORDS = [
    "paneer",
    "parotta",
    "biryani",
    "dosa",
    "tikka",
    "masala",
    "thali",
    "idli",
    "vada",
    "naan",
    "tandoori",
    "korma",
]


class Speak2EatAgent(Agent):
    """Voice agent with a fetched-cart reply verification hook."""

    def __init__(
        self,
        *,
        instructions: str,
        cart: dict[str, Any] | None = None,
        provider: FoodProvider | None = None,
        checkout_state: CheckoutState | None = None,
        taste_profile: TasteProfile | None = None,
        profile_loaded: bool = True,
        profile_refresh_fn: Callable[[], Awaitable[tuple[TasteProfile, str | None, bool]]] | None = None,
        ordering_mode: str = "disabled",
        tool_timeout_seconds: float = DEFAULT_TOOL_TIMEOUT_SECONDS,
        on_cart_changed: Callable[[dict[str, Any], str], Awaitable[None] | None] | None = None,
        on_checkout_requested: Callable[[ConfirmToken, str], Awaitable[None] | None] | None = None,
        on_mood_selected: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(instructions=instructions)
        self._provider: FoodProvider = provider or MockFoodProvider()
        self._checkout_state = checkout_state or CheckoutState(user_id="", session_id="")
        self._session_mood_tag: str | None = None
        self._on_mood_selected = on_mood_selected
        self._profile_refresh_fn = profile_refresh_fn
        self._ordering_mode = ordering_mode
        self._tool_timeout_seconds = tool_timeout_seconds
        self._session_extra_allergies: set[str] = set()
        self._session_extra_dislikes: set[str] = set()
        self._profile_refreshed_this_turn: bool = False
        self._active_mode: str = "voice"

        def _handle_mood(mood: str) -> None:
            self._session_mood_tag = mood
            if self._on_mood_selected is not None:
                self._on_mood_selected(mood)

        self._dispatcher = ToolDispatcher(
            self._provider,
            self._checkout_state,
            taste_profile=taste_profile,
            profile_loaded=profile_loaded,
            on_save_preference=self._persist_single_preference,
            on_reload_preferences=self.refresh_profile,
            on_mood_selected=_handle_mood,
            on_get_last_order=self._fetch_last_order,
            on_get_usual=self._fetch_usual,
            on_get_past_orders=self._fetch_past_orders,
            on_get_order_history=self._fetch_order_history,
            on_get_pairings=self._fetch_pairings,
        )
        self._on_cart_changed = on_cart_changed
        self._on_checkout_requested = on_checkout_requested
        self._fetched_cart: dict[str, Any] = (
            cart
            if cart is not None
            else {
                "provider": getattr(self._provider, "provider_name", "mock"),
                "items": [],
                "subtotal_paise": 0,
                "fees_paise": 0,
                "total_paise": 0,
            }
        )
        self._latest_summary_hash: str = summary_hash(self._fetched_cart)

    @property
    def profile_loaded(self) -> bool:
        """Return True iff the user's saved profile has loaded at least once."""
        return self._dispatcher.profile_loaded

    @property
    def tool_calls_this_turn(self) -> int:
        """Return tool call count for the current turn."""
        return self._dispatcher.calls_this_turn

    @property
    def tools_called_this_turn(self) -> tuple[str, ...]:
        """Return ordered tuple of tool names called in the current turn."""
        return self._dispatcher.tools_called_this_turn

    def _merge_session_safety_extras(self, profile: TasteProfile) -> TasteProfile:
        from dataclasses import replace

        if not self._session_extra_allergies and not self._session_extra_dislikes:
            return profile
        allergies = list(profile.allergies)
        for a in self._session_extra_allergies:
            if a not in allergies:
                allergies.append(a)
        dislikes = list(profile.dislikes)
        for d in self._session_extra_dislikes:
            if d not in dislikes:
                dislikes.append(d)
        return replace(profile, allergies=tuple(allergies), dislikes=tuple(dislikes))

    async def _update_instructions_from_profile(self, profile: TasteProfile, *, loaded: bool) -> None:
        from backend_client import format_taste_profile_for_prompt

        if not loaded:
            context = (
                "PROFILE_STATUS: unavailable. Your saved dietary preferences and allergies "
                "could not be loaded right now. Never guess them, never recommend dishes as safe, "
                "and ask if the user would like you to retry."
            )
        else:
            context = format_taste_profile_for_prompt(profile) or (
                "PROFILE_STATUS: loaded (no saved diet or allergies configured yet)."
            )
        new_instructions = build_prompt(context, ordering_mode=self._ordering_mode)
        update_fn = getattr(self, "update_instructions", None)
        if callable(update_fn):
            try:
                maybe_coro = update_fn(new_instructions)
                if inspect.isawaitable(maybe_coro):
                    await maybe_coro
                return
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to update instructions after profile refresh: %s", type(exc).__name__)
        if hasattr(self, "_instructions"):
            self._instructions = new_instructions

    async def refresh_profile(self) -> bool:
        """Refresh the saved taste profile with a short timeout.

        - If refresh succeeds: updates profile (preserving session-only allergies/dislikes)
          and updates instructions so the LLM sees changes immediately.
        - If refresh fails: keeps the last loaded profile if one was previously loaded.
        Returns True if a valid profile is currently loaded, else False.
        """
        if self._profile_refresh_fn is None:
            return self._dispatcher.profile_loaded
        try:
            refreshed_profile, _prompt_block, loaded = await self._profile_refresh_fn()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Taste profile refresh failed: %s", type(exc).__name__)
            loaded = False
            refreshed_profile = TasteProfile()
        if loaded:
            merged = self._merge_session_safety_extras(refreshed_profile)
            self._dispatcher.set_taste_profile(merged)
            self._dispatcher.set_profile_loaded(True)
            await self._update_instructions_from_profile(merged, loaded=True)
            self._profile_refreshed_this_turn = True
            return True
        if self._dispatcher.profile_loaded:
            logger.info("Taste profile refresh failed; keeping last loaded profile")
            self._profile_refreshed_this_turn = True
            return True
        await self._update_instructions_from_profile(TasteProfile(), loaded=False)
        self._profile_refreshed_this_turn = True
        return False

    def diet_conflict_note(self, user_text: str) -> str | None:
        """Return a conflict note if user_text conflicts with the currently loaded saved diet."""
        if not self._dispatcher.profile_loaded:
            return None
        return detect_diet_conflict_in_request(user_text, self._dispatcher.taste_profile.diet)

    def reset_turn(self) -> None:
        """Reset per-turn tool call cap and per-turn profile refresh flag."""
        self._profile_refreshed_this_turn = False
        self._dispatcher.reset_turn()

    async def reset_after_order(self) -> None:
        """Clear checkout state, leftover discovery filters, re-fetch cart, and reset chat_ctx."""
        self._checkout_state.active_token = None
        self._checkout_state.awaiting_confirm = False
        self._checkout_state.last_heard_summary_hash = None
        self._dispatcher.clear_discovery_state()
        self._dispatcher.clear_known_dish_prices()
        await self._sync_cart_from_provider()
        chat_ctx = getattr(self, "chat_ctx", None)
        update_fn = getattr(self, "update_chat_ctx", None)
        if chat_ctx is not None and callable(update_fn):
            items = getattr(chat_ctx, "items", None)
            system_items = (
                [item for item in items if getattr(item, "role", None) == "system"]
                if isinstance(items, list)
                else []
            )
            maybe_coro = update_fn(ChatContext(system_items))
            if inspect.isawaitable(maybe_coro):
                await maybe_coro

    def set_fetched_cart(self, cart: dict[str, Any]) -> None:
        """Update the latest fetched cart used to verify spoken replies."""
        self._fetched_cart = cart
        self._latest_summary_hash = summary_hash(cart)

    async def _sync_cart_from_provider(self, *, mark_heard: bool = False) -> None:
        """Re-read the cart from the provider, compute summary_hash, and notify."""
        fresh_cart = await self._provider.get_cart()
        self.set_fetched_cart(fresh_cart)
        if mark_heard:
            self._checkout_state.last_heard_summary_hash = self._latest_summary_hash
        if self._on_cart_changed is not None:
            try:
                maybe_coro = self._on_cart_changed(fresh_cart, self._latest_summary_hash)
                if inspect.isawaitable(maybe_coro):
                    await maybe_coro
            except Exception as exc:  # noqa: BLE001
                logger.warning("Cart change callback failed: %s", type(exc).__name__)

    async def _call_tool(
        self,
        tool_name: str,
        raw_args: dict[str, Any] | None = None,
        *,
        cart_mutated: bool = False,
        mark_heard: bool = False,
        publish_checkout: bool = False,
    ) -> str:
        if tool_name in {"add_to_cart", "set_cart_item_quantity", "request_checkout"}:
            await self.refresh_profile()
        try:
            result = await asyncio.wait_for(
                self._dispatcher.call(tool_name, raw_args),
                timeout=self._tool_timeout_seconds,
            )
        except TimeoutError:
            logger.warning("Tool %s timed out after %.1fs", tool_name, self._tool_timeout_seconds)
            if cart_mutated:
                try:
                    fresh_cart = await self._provider.get_cart()
                    self.set_fetched_cart(fresh_cart)
                    items = fresh_cart.get("items") or []
                    if items:
                        summary = ", ".join(
                            f"{i.get('name', '')} x{i.get('quantity', 1)}" for i in items
                        )
                        return (
                            f"Tool error: {tool_name} timed out. I checked your cart first so nothing "
                            f"is added twice: your cart currently has {summary}. Ask the user before retrying."
                        )
                    return (
                        f"Tool error: {tool_name} timed out. I checked your cart and it is currently empty. "
                        "Offer to retry."
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Cart check after timeout failed: %s", type(exc).__name__)
                    return (
                        f"Tool error: {tool_name} timed out and I couldn't verify your cart. "
                        "Do not retry automatically; ask the user to check their cart first."
                    )
            return f"Tool error: {tool_name} timed out. Tell the user and offer to retry."
        except ValidationError as exc:
            errors = exc.errors(include_url=False)
            if errors:
                first = errors[0]
                loc = ".".join(str(p) for p in first.get("loc", ()))
                msg = str(first.get("msg", "invalid input")).removeprefix("Value error, ").strip()
                detail = f"{loc}: {msg}" if loc else msg
                return f"Tool error: {detail}"
            return "Tool error: invalid arguments"
        except (TypeError, ValueError, KeyError) as exc:
            first_line = str(exc).splitlines()[0].strip() if str(exc) else type(exc).__name__
            return f"Tool error: {first_line}"
        except Exception as exc:  # noqa: BLE001
            logger.warning("Tool %s failed: %s", tool_name, type(exc).__name__)
            return "Tool error: I couldn't complete that right now. Please try again."
        if cart_mutated or mark_heard:
            await self._sync_cart_from_provider(mark_heard=mark_heard)
        if publish_checkout and self._on_checkout_requested is not None:
            token_obj = self._checkout_state.active_token
            if token_obj is not None:
                summary_text = render_cart_summary(self._fetched_cart)
                try:
                    maybe_coro = self._on_checkout_requested(token_obj, summary_text)
                    if inspect.isawaitable(maybe_coro):
                        await maybe_coro
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Checkout callback failed: %s", type(exc).__name__)
        return result

    @function_tool
    async def search_restaurants(
        self,
        query: str = "",
        cuisine: str | None = None,
        list_all: bool = False,
    ) -> str:
        """Search restaurants by name, dish, or cuisine. Set list_all=True to return all restaurants (names and cuisines only) and available cuisines."""
        return await self._call_tool(
            "search_restaurants",
            {"query": query, "cuisine": cuisine, "list_all": list_all},
        )

    @function_tool
    async def get_menu(self, restaurant_id: str | None = None, query: str | None = None) -> str:
        """Get menu items for a restaurant. If restaurant_id is omitted, uses the cart's restaurant (or last browsed menu).

        Pass query to search dishes or breads/rice on that restaurant's menu (e.g. 'naan').
        For restaurant_id, use the id from the tool results, never the name.
        """
        return await self._call_tool("get_menu", {"restaurant_id": restaurant_id, "query": query})

    @function_tool
    async def add_to_cart(self, item_id: str, quantity: int | None = 1) -> str:
        """Add an item to the cart (defaults quantity to 1). For item_id, use the id from the tool results, never the name."""
        return await self._call_tool(
            "add_to_cart", {"item_id": item_id, "quantity": quantity}, cart_mutated=True
        )

    @function_tool
    async def remove_from_cart(self, item_id: str) -> str:
        """Remove an item from the cart. For item_id, use the id from the tool results, never the name."""
        return await self._call_tool("remove_from_cart", {"item_id": item_id}, cart_mutated=True)

    @function_tool
    async def set_cart_item_quantity(self, item_id: str, quantity: int | None = 1) -> str:
        """Set the exact quantity of an item in the cart. For item_id, use the id from the tool results, never the name."""
        return await self._call_tool(
            "set_cart_item_quantity", {"item_id": item_id, "quantity": quantity}, cart_mutated=True
        )

    @function_tool
    async def get_cart(self) -> str:
        """Get the current cart contents and total."""
        return await self._call_tool("get_cart", {}, mark_heard=True)

    @function_tool
    async def request_checkout(self) -> str:
        """Prepare checkout summary and ask the user to tap Confirm in the app."""
        return await self._call_tool(
            "request_checkout", {}, mark_heard=True, publish_checkout=True
        )

    @function_tool
    async def get_recommendations(
        self,
        mood: str | None = None,
        restaurant_id: str | None = None,
        new_only: str | None = None,
        restaurant_count: int | None = None,
        dishes_per_restaurant: int | None = None,
        cuisine: str | None = None,
        distinct_cuisines: bool | None = None,
        spice: str | None = None,
        diet: str | None = None,
        max_price_rupees: int | None = None,
        exclude_already_offered: bool = False,
        reset_filters: bool = False,
    ) -> str:
        """Recommend dishes or restaurants using history, saved safety filters, and the user's current request.

        For mood, map to: comfort, light, spicy_craving, celebrate, quick, healthy.
        Use new_only="restaurants" for new places or "dishes" for new dishes (never treats failed history lookup as empty).
        Keep restaurant_count and dishes_per_restaurant separate. Set distinct_cuisines=True when different cuisines are asked.
        For spice, map high spice requests to "high" (prioritizes hot/extra_hot first), or use mild/medium/hot/extra_hot.
        Pass max_price_rupees only when the user asks for a price limit in this search (e.g. "under 150"); it stays active for "show me more" (exclude_already_offered=True) and drops on any new search.
        Set exclude_already_offered=True for "show me more" so active filters (including cuisine and max_price_rupees) stay in effect.
        Passing cuisine=None without exclude_already_offered=True drops any prior cuisine filter.
        Empty cuisine searches automatically relax cuisine (never diet or allergies) in the same turn.
        """
        return await self._call_tool(
            "get_recommendations",
            {
                "mood": mood,
                "restaurant_id": restaurant_id,
                "new_only": new_only,
                "restaurant_count": restaurant_count,
                "dishes_per_restaurant": dishes_per_restaurant,
                "cuisine": cuisine,
                "distinct_cuisines": distinct_cuisines,
                "spice": spice,
                "diet": diet,
                "max_price_rupees": max_price_rupees,
                "exclude_already_offered": exclude_already_offered,
                "reset_filters": reset_filters,
            },
        )

    def record_placed_order(
        self,
        cart: dict[str, Any],
        *,
        total_paise: int | None = None,
        placed_at: str | None = None,
        status: str = "SIMULATED",
    ) -> None:
        """Record a verified placed order for same-session get_last_order and favorites."""
        self._dispatcher.record_order_context(
            cart,
            total_paise=total_paise,
            placed_at=placed_at,
            status=status,
        )

    @function_tool
    async def get_last_order(self, repeat: bool = False) -> str:
        """Fetch the user's most recent successful order (SIMULATED or PLACED).

        Use repeat=False to answer questions about the last/previous order (including follow-ups like 'how much was it?').
        Use repeat=True for 'repeat my last order' or 'same as last time' to recheck live availability, price, diet, and allergies before asking to add.
        """
        return await self._call_tool("get_last_order", {"repeat": repeat})

    @function_tool
    async def get_usual_order(self, restaurant_name: str | None = None) -> str:
        """Fetch the user's usual order and check live menu prices and availability. Never adds to the cart."""
        return await self._call_tool(
            "get_usual_order",
            {"restaurant_name": restaurant_name},
        )

    @function_tool
    async def get_past_orders(self, restaurant_name: str | None = None) -> str:
        """Fetch up to 5 recent past orders, optionally scoped to a restaurant name."""
        return await self._call_tool(
            "get_past_orders",
            {"restaurant_name": restaurant_name},
        )

    @function_tool
    async def get_pairings(self, item_id: str) -> str:
        """Fetch items that frequently co-occur with item_id in the user's own past orders."""
        return await self._call_tool("get_pairings", {"item_id": item_id})

    async def _fetch_last_order(self) -> dict[str, Any] | None:
        return await fetch_last_order(self._checkout_state.user_id)

    async def _fetch_usual(self, restaurant_name: str | None) -> dict[str, Any] | None:
        return await fetch_usual_order(
            self._checkout_state.user_id,
            restaurant_name=restaurant_name,
        )

    async def _fetch_past_orders(self, restaurant_id: str | None) -> list[dict[str, Any]] | None:
        return await fetch_past_orders(
            self._checkout_state.user_id,
            limit=5,
            restaurant_id=restaurant_id,
        )

    async def _fetch_order_history(self) -> list[dict[str, Any]] | None:
        """Fetch up to 100 successful past orders strictly for new-vs-ordered filtering."""
        return await fetch_past_orders(
            self._checkout_state.user_id,
            limit=100,
        )

    async def _fetch_pairings(
        self, item_id: str, restaurant_id: str | None
    ) -> list[dict[str, Any]] | None:
        return await fetch_item_pairings(
            self._checkout_state.user_id,
            item_id=item_id,
            restaurant_id=restaurant_id,
        )

    @function_tool
    async def save_favorite(self, kind: str, id: str) -> str:
        """Save a dish or restaurant as a favorite using its exact id from the last fetched menu or order.

        kind must be 'dish' or 'restaurant'.
        """
        return await self._call_tool("save_favorite", {"kind": kind, "id": id})

    def apply_transcript_safety_filters(self, transcript: str) -> DetectedSafetyPrefs:
        """Apply detected allergy/dislike phrases to the session filter immediately (not persisted)."""
        updated, detected = apply_detected_safety_prefs(
            self._dispatcher.taste_profile, transcript
        )
        if detected.allergies or detected.dislikes:
            self._session_extra_allergies.update(detected.allergies)
            self._session_extra_dislikes.update(detected.dislikes)
            self._dispatcher.set_taste_profile(updated)
            if self._fetched_cart.get("items"):
                self._checkout_state.last_heard_summary_hash = None
                self._checkout_state.active_token = None
                self._checkout_state.awaiting_confirm = False
        return detected

    @function_tool
    async def get_preferences(self) -> str:
        """Reload and return the user's saved preferences (diet, allergies, dislikes, spice level, cuisines, and budget)."""
        return await self._call_tool("get_preferences", {})

    @function_tool
    async def set_preference(
        self,
        field: str,
        value: str,
        action: str = "add",
        confirmed: bool = False,
    ) -> str:
        """Add, remove, or set one user preference field after reading it back and getting user confirmation.

        field must be one of: diet, spice_level, allergies, cuisines, budget_min_paise, budget_max_paise, dislikes.
        action must be 'add' (default) or 'remove' for list fields (allergies, cuisines, dislikes).
        Never call this for search phrases like "different cuisine" or "other dishes"; use get_recommendations instead.
        Call with confirmed=False first to get the read-back prompt, then confirmed=True after the user agrees.
        """
        result = await self._call_tool(
            "set_preference",
            {"field": field, "value": value, "action": action, "confirmed": confirmed},
        )
        if confirmed and result.startswith("Saved "):
            await self._update_instructions_from_profile(
                self._dispatcher.taste_profile,
                loaded=self._dispatcher.profile_loaded,
            )
        return result

    async def _persist_single_preference(self, field: str, value: str) -> bool:
        """Persist a validated preference field to the internal backend endpoint."""
        numeric_user_id = parse_numeric_user_id(self._checkout_state.user_id)
        if numeric_user_id is None:
            return True
        payload: dict[str, Any]
        if field in {"diet", "spice_level"}:
            payload = {field: value}
        elif field in {"allergies", "cuisines", "dislikes"}:
            payload = {field: [p.strip() for p in value.split(",") if p.strip()]}
        elif field == "budget_min_paise":
            payload = {"budget_min_paise": int(value)}
        elif field == "budget_max_paise":
            payload = {"budget_max_paise": int(value)}
        elif field == "budget_max_inr":
            payload = {"budget_max_paise": int(value) * 100}
        else:
            return False

        limits_cfg = AgentLimitsConfig.from_env()
        secret = limits_cfg.agent_secret.get_secret_value()
        if not secret:
            return False
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.put(
                    f"{limits_cfg.backend_url}/api/internal/preferences/{numeric_user_id}",
                    json=payload,
                    headers={"X-Agent-Secret": secret},
                )
                return resp.status_code < 400
        except Exception as exc:  # noqa: BLE001
            logger.warning("Preference save request failed: %s", type(exc).__name__)
            return False

    def set_active_mode(self, mode: str) -> None:
        """Record active turn mode ('chat' or 'voice') for TURN_TOOLS logging."""
        if mode in ("chat", "voice"):
            self._active_mode = mode

    def verify_reply(
        self,
        reply_text: str,
        *,
        allowed_prices: tuple[float, ...] | list[float] | frozenset[float] = (),
        allowed_dish_prices: dict[str, float] | None = None,
    ) -> str:
        """Verify reply text against the latest fetched cart, dish-price pairs, and optional tool prices."""
        dish_prices = (
            allowed_dish_prices
            if allowed_dish_prices is not None
            else self._dispatcher.known_dish_prices
        )
        return verify_spoken_reply(
            reply_text,
            self._fetched_cart,
            allowed_prices=allowed_prices,
            allowed_dish_prices=dish_prices,
            allowed_dish_prices_by_restaurant=self._dispatcher.known_dish_prices_by_restaurant,
            restaurant_names=self._dispatcher.known_restaurant_names,
            active_restaurant_id=self._dispatcher.active_menu_restaurant_id,
        )

    async def llm_node(
        self,
        chat_ctx: llm.ChatContext,
        tools: list[llm.Tool],
        model_settings: ModelSettings,
    ) -> AsyncGenerator[llm.ChatChunk | str | FlushSentinel, None]:
        """Wrap default LLM node with awaited profile refresh, diet conflict note, and opening-sentence stall guard.

        - Awaits profile refresh before generating ANY reply (including preemptive voice turns).
        - Injects a diet conflict note into a copy of `chat_ctx` when the user's request conflicts
          with their saved diet (works in voice and chat alike).
        - For voice latency, buffers only until the end of the opening sentence (or
          `_OPENING_CHECK_MAX_CHARS`), and flushes immediately if any tool call arrives
          or a tool has already run this turn.
        """
        if not self._profile_refreshed_this_turn and self._profile_refresh_fn is not None:
            profile_ok = await self.refresh_profile()
            if not profile_ok:
                yield PROFILE_UNAVAILABLE_LINE
                return

        effective_ctx = chat_ctx
        if chat_ctx is not None:
            items = getattr(chat_ctx, "items", None)
            if isinstance(items, list):
                last_user_text = ""
                for item in reversed(items):
                    if getattr(item, "role", None) == "user":
                        tc = getattr(item, "text_content", None)
                        if isinstance(tc, str) and tc.strip():
                            last_user_text = tc.strip()
                            break
                        content = getattr(item, "content", None)
                        if isinstance(content, list):
                            joined = "".join(c for c in content if isinstance(c, str)).strip()
                            if joined:
                                last_user_text = joined
                                break
                        elif isinstance(content, str) and content.strip():
                            last_user_text = content.strip()
                            break
                if last_user_text:
                    self.apply_transcript_safety_filters(last_user_text)
                    conflict_note = self.diet_conflict_note(last_user_text)
                    if conflict_note:
                        copy_fn = getattr(chat_ctx, "copy", None)
                        target_ctx = copy_fn() if callable(copy_fn) else chat_ctx
                        target_items = getattr(target_ctx, "items", None)
                        if isinstance(target_items, list):
                            for item in reversed(target_items):
                                if getattr(item, "role", None) == "user":
                                    existing = getattr(item, "content", None)
                                    if isinstance(existing, list):
                                        if not any(conflict_note in str(c) for c in existing):
                                            item.content = [*existing, f"\n[{conflict_note}]"]
                                    elif isinstance(existing, str) and conflict_note not in existing:
                                        item.content = f"{existing}\n[{conflict_note}]"
                                    break
                        effective_ctx = target_ctx

        saw_content = False
        saw_tool_call = self._dispatcher.calls_this_turn > 0
        opening_resolved = saw_tool_call
        opening_buf: list[Any] = []
        opening_text = ""

        try:
            async for chunk in Agent.default.llm_node(self, effective_ctx, tools, model_settings):
                chunk_text = ""
                chunk_has_tool = False
                if isinstance(chunk, str):
                    chunk_text = chunk
                    if chunk.strip():
                        saw_content = True
                elif isinstance(chunk, llm.ChatChunk) and chunk.delta is not None:
                    if chunk.delta.tool_calls:
                        chunk_has_tool = True
                        saw_content = True
                    if chunk.delta.content:
                        chunk_text = chunk.delta.content
                        if chunk_text.strip():
                            saw_content = True

                if chunk_has_tool:
                    saw_tool_call = True
                    if not opening_resolved:
                        opening_resolved = True
                        for buffered in opening_buf:
                            yield buffered
                        opening_buf.clear()
                    yield chunk
                    continue

                if opening_resolved:
                    yield chunk
                    continue

                opening_buf.append(chunk)
                opening_text += chunk_text
                if _SENTENCE_END_RE.search(opening_text) or len(opening_text) >= _OPENING_CHECK_MAX_CHARS:
                    opening_resolved = True
                    if not saw_tool_call and self._dispatcher.calls_this_turn == 0 and looks_like_deferred_action(opening_text):
                        opening_buf.clear()
                        yield STALLED_SEARCH_RETRY_LINE
                        return
                    for buffered in opening_buf:
                        yield buffered
                    opening_buf.clear()

            if not opening_resolved and opening_buf:
                if not saw_tool_call and self._dispatcher.calls_this_turn == 0 and looks_like_deferred_action(opening_text):
                    yield STALLED_SEARCH_RETRY_LINE
                    return
                for buffered in opening_buf:
                    yield buffered
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM node failed: %s", type(exc).__name__)
            if not saw_content:
                yield FALLBACK_ERROR_LINE
                return
        if get_agent_settings().is_dev and self._active_mode != "chat":
            logger.info(
                "TURN_TOOLS mode=voice tools=%s",
                list(self._dispatcher.tools_called_this_turn),
            )
        if not saw_content:
            yield FALLBACK_ERROR_LINE

    async def tts_node(
        self, text: AsyncIterable[str], model_settings: ModelSettings
    ) -> AsyncIterable[rtc.AudioFrame]:
        """Buffer short reply text, verify against fetched cart, then synthesize."""
        chunks = [chunk async for chunk in text]
        full_text = "".join(chunks)
        verified = self.verify_reply(full_text) if full_text.strip() else full_text
        if full_text.strip() and not verified.strip():
            verified = FALLBACK_ERROR_LINE

        async def _verified_stream() -> AsyncIterable[str]:
            if verified:
                yield verified

        async for frame in Agent.default.tts_node(self, _verified_stream(), model_settings):
            yield frame


def create_session(limits_config: AgentLimitsConfig | None = None) -> AgentSession:
    """Create and configure the LiveKit AgentSession."""
    cfg = limits_config or AgentLimitsConfig.from_env()
    agent_cfg = get_agent_settings()
    api_key = agent_cfg.openai_api_key.get_secret_value()
    chat_model = agent_cfg.openai_chat_model
    stt_model = agent_cfg.openai_stt_model

    stt = (
        openai.STT(
            model=stt_model,
            language="en",
            keywords=INITIAL_DISH_KEYWORDS,
        )
        if api_key
        else None
    )
    llm = (
        openai.LLM(
            model=chat_model,
            max_retries=0,
            max_completion_tokens=cfg.llm_max_output_tokens,
        )
        if (api_key and chat_model)
        else None
    )

    tts_base_url = agent_cfg.kokoro_base_url
    kokoro_tts = openai.TTS(
        model="kokoro",
        voice=agent_cfg.kokoro_voice,
        api_key="not-needed",
        base_url=tts_base_url,
        client=openai_sdk.AsyncClient(
            api_key="not-needed",
            base_url=tts_base_url,
            http_client=httpx.AsyncClient(verify=_WORKER_SSL_CONTEXT),
        ),
        response_format="wav",
    )

    return AgentSession(
        vad=silero.VAD.load(),
        stt=stt,
        llm=llm,
        tts=tts.StreamAdapter(
            tts=kokoro_tts,
            sentence_tokenizer=tokenize.basic.SentenceTokenizer(),
        ),
        turn_handling=TurnHandlingOptions(
            interruption={
                "enabled": True,
                "mode": "vad",
                "min_duration": 0.4,
                "min_words": 0,
                "resume_false_interruption": True,
                "false_interruption_timeout": 1.5,
            },
        ),
        aec_warmup_duration=0.5,
    )
