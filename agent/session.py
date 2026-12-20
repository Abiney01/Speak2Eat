"""Speak2EatAgent tool definitions and LiveKit AgentSession wiring."""

import inspect
import logging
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
from guard import verify_spoken_reply
from limits import AgentLimitsConfig
from memory import StructuredMemory  # noqa: F401
from recommender import TasteProfile
from safety_phrases import DetectedSafetyPrefs, apply_detected_safety_prefs
from settings import get_agent_settings
from tools import FoodProvider, MockFoodProvider, ToolDispatcher

logger = logging.getLogger("speak2eat.agent")
_WORKER_SSL_CONTEXT = ssl.create_default_context()
FALLBACK_ERROR_LINE = (
    "Sorry, I ran into a snag processing that. Could you please try again?"
)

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
        on_cart_changed: Callable[[dict[str, Any], str], Awaitable[None] | None] | None = None,
        on_checkout_requested: Callable[[ConfirmToken, str], Awaitable[None] | None] | None = None,
        on_mood_selected: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(instructions=instructions)
        self._provider: FoodProvider = provider or MockFoodProvider()
        self._checkout_state = checkout_state or CheckoutState(user_id="", session_id="")
        self._session_mood_tag: str | None = None
        self._on_mood_selected = on_mood_selected

        def _handle_mood(mood: str) -> None:
            self._session_mood_tag = mood
            if self._on_mood_selected is not None:
                self._on_mood_selected(mood)

        self._dispatcher = ToolDispatcher(
            self._provider,
            self._checkout_state,
            taste_profile=taste_profile,
            on_save_preference=self._persist_single_preference,
            on_mood_selected=_handle_mood,
            on_get_usual=self._fetch_usual,
            on_get_past_orders=self._fetch_past_orders,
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

    def reset_turn(self) -> None:
        """Reset per-turn tool call cap."""
        self._dispatcher.reset_turn()

    async def reset_after_order(self) -> None:
        """Clear checkout state, re-fetch and publish cart, and reset chat_ctx to system-only."""
        self._checkout_state.active_token = None
        self._checkout_state.awaiting_confirm = False
        self._checkout_state.last_heard_summary_hash = None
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
        try:
            result = await self._dispatcher.call(tool_name, raw_args)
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
    async def search_restaurants(self, query: str, cuisine: str | None = None) -> str:
        """Search restaurants by name, dish, or optional cuisine."""
        return await self._call_tool("search_restaurants", {"query": query, "cuisine": cuisine})

    @function_tool
    async def get_menu(self, restaurant_id: str) -> str:
        """Get menu items for a restaurant. For restaurant_id, use the id from the tool results, never the name."""
        return await self._call_tool("get_menu", {"restaurant_id": restaurant_id})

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
    ) -> str:
        """Recommend up to two dishes (one familiar, one new when available) using history, preferences, and optional mood.

        For mood, map what the user says to one of: comfort, light, spicy_craving, celebrate, quick, healthy.
        """
        return await self._call_tool(
            "get_recommendations",
            {"mood": mood, "restaurant_id": restaurant_id},
        )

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

    async def _fetch_usual(self, restaurant_name: str | None) -> dict[str, Any] | None:
        return await fetch_usual_order(
            self._checkout_state.user_id,
            restaurant_name=restaurant_name,
        )

    async def _fetch_past_orders(self, restaurant_id: str | None) -> list[dict[str, Any]] | None:
        return await fetch_past_orders(
            self._checkout_state.user_id,
            restaurant_id=restaurant_id,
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
            self._dispatcher.set_taste_profile(updated)
            if self._fetched_cart.get("items"):
                self._checkout_state.last_heard_summary_hash = None
                self._checkout_state.active_token = None
                self._checkout_state.awaiting_confirm = False
        return detected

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
        Call with confirmed=False first to get the read-back prompt, then confirmed=True after the user agrees.
        """
        return await self._call_tool(
            "set_preference",
            {"field": field, "value": value, "action": action, "confirmed": confirmed},
        )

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

    def verify_reply(self, reply_text: str) -> str:
        """Verify reply text against the latest fetched cart."""
        return verify_spoken_reply(reply_text, self._fetched_cart)

    async def llm_node(
        self,
        chat_ctx: llm.ChatContext,
        tools: list[llm.Tool],
        model_settings: ModelSettings,
    ) -> AsyncGenerator[llm.ChatChunk | str | FlushSentinel, None]:
        """Wrap default LLM node so errors or empty output yield a calm spoken fallback."""
        saw_content = False
        try:
            async for chunk in Agent.default.llm_node(self, chat_ctx, tools, model_settings):
                if isinstance(chunk, str) and chunk.strip() or (
                    isinstance(chunk, llm.ChatChunk)
                    and chunk.delta is not None
                    and (
                        (chunk.delta.content and chunk.delta.content.strip())
                        or chunk.delta.tool_calls
                    )
                ):
                    saw_content = True
                yield chunk
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM node failed: %s", type(exc).__name__)
            if not saw_content:
                yield FALLBACK_ERROR_LINE
                return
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
