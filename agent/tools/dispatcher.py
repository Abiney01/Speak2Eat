"""ToolDispatcher, argument/reference resolution, and untrusted output wrapping."""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import replace
from difflib import SequenceMatcher
from typing import Any

from gate import CheckoutState, render_cart_summary
from recommender import (
    FavoriteDishRef,
    FavoriteRestaurantRef,
    TasteProfile,
    recommend_dishes,
)
from settings import get_agent_settings
from tools.provider import FoodProvider, OrderingDisabledError
from tools.schemas import (
    _TOOL_SCHEMAS,
    ALLOWED_MODEL_TOOLS,
    MAX_ITEMS_PER_CART,
    MAX_TOOL_CALLS_PER_TURN,
    CartItemAddArgs,
    CartItemRemoveArgs,
    CartItemSetArgs,
    GetMenuArgs,
    GetRecommendationsArgs,
    SaveFavoriteArgs,
    SearchRestaurantsArgs,
    SetPreferenceArgs,
)
from untrusted import PLACEHOLDER, sanitize_untrusted_text, wrap_untrusted_text

logger = logging.getLogger("speak2eat.tools")

_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,40}$")


def _should_log_tool_results() -> bool:
    return get_agent_settings().log_tool_results


def sanitize_tool_description(description: str) -> str:
    """Sanitize an external MCP tool description before exposing it."""
    cleaned, flagged = sanitize_untrusted_text(description, field="tool_description")
    return PLACEHOLDER if flagged else cleaned


def _format_paise_rupees(paise: int) -> str:
    """Format integer paise as a human-readable rupee string."""
    if paise % 100 == 0:
        return str(paise // 100)
    return f"{paise / 100:.2f}".rstrip("0").rstrip(".")


def _format_cart_result(cart: dict[str, Any]) -> str:
    items = cart.get("items", [])
    wrapped_items = [
        f"{wrap_untrusted_text(str(item.get('name', '')), field='dish_name')} x{item.get('quantity', 1)}"
        for item in items
    ]
    if "total_paise" in cart:
        total_str = _format_paise_rupees(int(cart["total_paise"]))
    else:
        total_str = str(cart.get("total", 0))
    joined = ", ".join(wrapped_items) if wrapped_items else "empty"
    return f"Cart (already includes this turn's changes): {joined}. Total rupees {total_str}."


def _clean_ref(ref: str) -> str:
    """Strip control characters, collapse whitespace, and truncate to 40 chars."""
    no_ctrl = "".join(ch for ch in ref if unicodedata.category(ch)[0] != "C")
    return " ".join(no_ctrl.split())[:40]


def _resolve_from_candidates(
    ref: str,
    candidates: list[dict[str, Any]],
    *,
    kind: str,
) -> tuple[str | None, str | None]:
    """Resolve a model-provided reference against provider candidates.

    Order: exact id, exact name (case-insensitive), unique normalized substring,
    fuzzy match (difflib ratio >= 0.85 with >= 0.05 margin over runner-up).
    """
    cleaned = _clean_ref(ref)
    options = ", ".join(
        f"{c.get('id', '')}: {c.get('name', '')}" for c in candidates[:8]
    )
    err_msg = f"Tool error: unknown {kind} '{cleaned}'. Valid options: {options}"

    if not cleaned:
        return None, err_msg

    # 1. Exact ID
    for c in candidates:
        cid = str(c.get("id", ""))
        if cid == cleaned:
            return cid, None

    q_lower = cleaned.lower()

    # 2. Exact name (case-insensitive)
    exact_names = [
        c for c in candidates if str(c.get("name", "")).strip().lower() == q_lower
    ]
    if len(exact_names) == 1:
        return str(exact_names[0].get("id", "")), None
    if len(exact_names) > 1:
        return None, err_msg

    # 3. Unique normalized substring
    sub_matches = [
        c
        for c in candidates
        if q_lower in " ".join(str(c.get("name", "")).lower().split())
    ]
    if len(sub_matches) == 1:
        return str(sub_matches[0].get("id", "")), None
    if len(sub_matches) > 1:
        return None, err_msg

    # 4. Fuzzy match (difflib ratio >= 0.85 with clear margin over runner-up)
    scored: list[tuple[float, dict[str, Any]]] = []
    for c in candidates:
        name_norm = " ".join(str(c.get("name", "")).lower().split())
        ratio = SequenceMatcher(None, q_lower, name_norm).ratio()
        scored.append((ratio, c))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    if scored and scored[0][0] >= 0.85:
        best_score, best_cand = scored[0]
        runner_up = scored[1][0] if len(scored) > 1 else 0.0
        if len(scored) == 1 or (best_score - runner_up) >= 0.05:
            return str(best_cand.get("id", "")), None

    return None, err_msg


class ToolDispatcher:
    """Enforces tool allowlist, per-turn call cap, strict schemas, and result wrapping."""

    def __init__(
        self,
        provider: FoodProvider,
        checkout_state: CheckoutState,
        *,
        taste_profile: TasteProfile | None = None,
        on_save_favorite: Callable[[str, dict[str, Any]], Awaitable[bool]] | None = None,
        on_save_preference: Callable[[str, str], Awaitable[bool]] | None = None,
        on_mood_selected: Callable[[str], None] | None = None,
    ) -> None:
        self._provider = provider
        self._checkout_state = checkout_state
        self._taste_profile: TasteProfile = taste_profile or TasteProfile()
        self._on_save_favorite = on_save_favorite
        self._on_save_preference = on_save_preference
        self._on_mood_selected = on_mood_selected
        self._calls_this_turn = 0
        self._all_restaurants: list[dict[str, Any]] | None = None
        self._last_searched_restaurants: list[dict[str, Any]] = []
        self._current_menu_restaurant_id: str | None = None
        self._current_menu_items: list[dict[str, Any]] = []
        self._last_order_restaurant: dict[str, Any] | None = None
        self._last_order_items: list[dict[str, Any]] = []

    @property
    def taste_profile(self) -> TasteProfile:
        """Return the current session-cached TasteProfile."""
        return self._taste_profile

    def set_taste_profile(self, profile: TasteProfile) -> None:
        """Update the session-cached TasteProfile."""
        self._taste_profile = profile

    def record_order_context(self, cart: dict[str, Any]) -> None:
        """Record the latest verified order's restaurant and items for save_favorite."""
        rest_id = str(cart.get("restaurant_id") or "")
        rest_name = str(cart.get("restaurant_name") or "")
        if rest_id:
            self._last_order_restaurant = {
                "id": rest_id,
                "name": rest_name,
                "provider": str(cart.get("provider") or "SWIGGY"),
            }
        items = cart.get("items")
        if isinstance(items, list):
            self._last_order_items = [
                {
                    "id": str(i.get("id") or ""),
                    "restaurant_id": rest_id,
                    "name": str(i.get("name") or ""),
                    "price_paise": int(i.get("price_paise", 0)),
                }
                for i in items
                if isinstance(i, dict) and i.get("id")
            ]

    def reset_turn(self) -> None:
        """Reset per-turn tool call counter."""
        self._calls_this_turn = 0

    async def resolve_restaurant(self, ref: str) -> tuple[str | None, str | None]:
        """Resolve a restaurant id or name to a validated provider restaurant_id."""
        if self._all_restaurants is None:
            self._all_restaurants = await self._provider.search_restaurants("", None)
        resolved_id, err = _resolve_from_candidates(
            ref, self._all_restaurants, kind="restaurant"
        )
        if err is not None or resolved_id is None:
            return None, err
        if not _ID_RE.match(resolved_id):
            return None, f"Tool error: invalid restaurant_id '{_clean_ref(ref)}'"
        return resolved_id, None

    async def resolve_item(self, ref: str) -> tuple[str | None, str | None]:
        """Resolve an item id or name against the restaurant menu fetched this session."""
        if self._current_menu_restaurant_id is None:
            return (
                None,
                "Tool error: no menu has been fetched this session. Call get_menu first.",
            )
        resolved_id, err = _resolve_from_candidates(
            ref, self._current_menu_items, kind="item"
        )
        if err is not None or resolved_id is None:
            return None, err
        if not _ID_RE.match(resolved_id):
            return None, f"Tool error: invalid item_id '{_clean_ref(ref)}'"
        return resolved_id, None

    async def call(self, tool_name: str, raw_args: dict[str, Any] | None = None) -> str:
        """Validate and execute an allowlisted model tool, wrapping untrusted output."""
        log_enabled = _should_log_tool_results()
        arg_keys = sorted((raw_args or {}).keys()) if isinstance(raw_args, dict) else []
        try:
            result = await self._execute_call(tool_name, raw_args)
        except Exception as exc:
            if log_enabled:
                logger.info(
                    "TOOL_RESULT tool=%s args=%s status=error exc=%s",
                    tool_name,
                    arg_keys,
                    type(exc).__name__,
                )
            raise
        if log_enabled:
            status = "error" if result.startswith("Tool error:") else "ok"
            if tool_name == "request_checkout":
                logger.info(
                    "TOOL_RESULT tool=%s args=%s status=%s",
                    tool_name,
                    arg_keys,
                    status,
                )
            else:
                logger.info(
                    "TOOL_RESULT tool=%s args=%s status=%s result=%r",
                    tool_name,
                    arg_keys,
                    status,
                    result[:200],
                )
        return result

    async def _execute_call(self, tool_name: str, raw_args: dict[str, Any] | None = None) -> str:
        """Internal validated execution for allowlisted model tools."""
        if tool_name not in ALLOWED_MODEL_TOOLS:
            raise ValueError(f"Tool '{tool_name}' is not allowlisted")

        if self._calls_this_turn >= MAX_TOOL_CALLS_PER_TURN:
            raise ValueError(
                f"Exceeded max tool calls per turn ({MAX_TOOL_CALLS_PER_TURN})"
            )

        schema = _TOOL_SCHEMAS[tool_name]
        args = schema.model_validate(raw_args or {})
        self._calls_this_turn += 1

        try:
            return await self._dispatch_validated(tool_name, args)
        except OrderingDisabledError:
            return "Ordering isn't available right now."

    async def _dispatch_validated(self, tool_name: str, args: Any) -> str:

        if tool_name == "search_restaurants":
            assert isinstance(args, SearchRestaurantsArgs)
            rows = await self._provider.search_restaurants(args.query, args.cuisine)
            self._last_searched_restaurants = list(rows)
            formatted = []
            for r in rows[:5]:
                raw_cuisines = r.get("cuisines") if r.get("cuisines") is not None else r.get("cuisine", "")
                cuisines_str = (
                    ", ".join(str(c) for c in raw_cuisines)
                    if isinstance(raw_cuisines, (list, tuple))
                    else str(raw_cuisines)
                )
                formatted.append(
                    f"id: {r.get('id', '')} | "
                    f"{wrap_untrusted_text(str(r.get('name', '')), field='restaurant_name')} | "
                    f"{wrap_untrusted_text(cuisines_str, field='cuisines')}"
                )
            if not formatted:
                if self._all_restaurants is None:
                    self._all_restaurants = await self._provider.search_restaurants("", None)
                cuisines_seen: list[str] = []
                for r in self._all_restaurants:
                    c_val = str(r.get("cuisines") or r.get("cuisine") or "").strip()
                    if c_val and c_val not in cuisines_seen:
                        cuisines_seen.append(c_val)
                cuisine_label = args.cuisine or "any"
                avail = ", ".join(cuisines_seen) if cuisines_seen else "none"
                return (
                    f"No restaurants found for '{args.query}' (cuisine: {cuisine_label}). "
                    f"Available cuisines: {avail}."
                )
            return "; ".join(formatted)

        if tool_name == "get_menu":
            assert isinstance(args, GetMenuArgs)
            resolved_id, err = await self.resolve_restaurant(args.restaurant_id)
            if err is not None or resolved_id is None:
                return err or "Tool error: unknown restaurant."
            items = await self._provider.get_menu(resolved_id)
            self._current_menu_restaurant_id = resolved_id
            self._current_menu_items = list(items)
            formatted = [
                f"{wrap_untrusted_text(str(item.get('name', '')), field='dish_name')} "
                f"(id={item.get('id', '')}, price={item['price_paise'] // 100 if 'price_paise' in item else item.get('price', 0)})"
                for item in items[:15]
            ]
            return "; ".join(formatted) if formatted else "No menu items found."

        if tool_name == "add_to_cart":
            assert isinstance(args, CartItemAddArgs)
            resolved_id, err = await self.resolve_item(args.item_id)
            if err is not None or resolved_id is None:
                return err or "Tool error: unknown item."
            current_cart = await self._provider.get_cart()
            current_items = current_cart.get("items", [])
            existing_ids = {str(i.get("id", "")) for i in current_items}
            if resolved_id not in existing_ids and len(current_items) >= MAX_ITEMS_PER_CART:
                raise ValueError(f"Cart cannot exceed {MAX_ITEMS_PER_CART} distinct items")
            updated = await self._provider.add_to_cart(resolved_id, args.quantity)
            self._checkout_state.invalidate_on_cart_change(updated)
            return _format_cart_result(updated)

        if tool_name == "remove_from_cart":
            assert isinstance(args, CartItemRemoveArgs)
            resolved_id, err = await self.resolve_item(args.item_id)
            if err is not None or resolved_id is None:
                return err or "Tool error: unknown item."
            updated = await self._provider.remove_from_cart(resolved_id)
            self._checkout_state.invalidate_on_cart_change(updated)
            return _format_cart_result(updated)

        if tool_name == "set_cart_item_quantity":
            assert isinstance(args, CartItemSetArgs)
            resolved_id, err = await self.resolve_item(args.item_id)
            if err is not None or resolved_id is None:
                return err or "Tool error: unknown item."
            current_cart = await self._provider.get_cart()
            current_items = current_cart.get("items", [])
            existing_ids = {str(i.get("id", "")) for i in current_items}
            if resolved_id not in existing_ids and len(current_items) >= MAX_ITEMS_PER_CART:
                raise ValueError(f"Cart cannot exceed {MAX_ITEMS_PER_CART} distinct items")
            updated = await self._provider.set_cart_item_quantity(resolved_id, args.quantity)
            self._checkout_state.invalidate_on_cart_change(updated)
            return _format_cart_result(updated)

        if tool_name == "get_cart":
            cart = await self._provider.get_cart()
            return _format_cart_result(cart)

        if tool_name == "get_recommendations":
            assert isinstance(args, GetRecommendationsArgs)
            if args.mood is not None and self._on_mood_selected is not None:
                self._on_mood_selected(args.mood)
            candidates = list(self._current_menu_items)
            if not candidates:
                restaurants = (
                    list(self._last_searched_restaurants)
                    if self._last_searched_restaurants
                    else await self._provider.search_restaurants("", None)
                )
                for r in restaurants[:3]:
                    rid = str(r.get("id") or "")
                    if rid:
                        candidates.extend(await self._provider.get_menu(rid))
            recs = recommend_dishes(candidates, self._taste_profile, mood=args.mood, limit=2)
            if not recs:
                return "No matching dishes found within your dietary preferences and budget."
            formatted_recs = [
                f"{wrap_untrusted_text(rec.name, field='dish_name')} "
                f"(id={rec.item_id}, restaurant_id={rec.restaurant_id}, "
                f"price={_format_paise_rupees(rec.price_paise)}, reason={rec.reason_code})"
                for rec in recs
            ]
            return "; ".join(formatted_recs)

        if tool_name == "save_favorite":
            assert isinstance(args, SaveFavoriteArgs)
            if args.kind == "dish":
                pool = [*self._current_menu_items, *self._last_order_items]
                match = next((i for i in pool if str(i.get("id") or "") == args.id), None)
                if match is None:
                    return (
                        f"Tool error: dish id '{_clean_ref(args.id)}' is not in the last fetched menu or order."
                    )
                rest_id = str(match.get("restaurant_id") or self._current_menu_restaurant_id or "")
                name = str(match.get("name") or "")
                price_paise = int(match.get("price_paise", 0))
                if not any(d.item_id == args.id for d in self._taste_profile.favorite_dishes):
                    new_fav = FavoriteDishRef(
                        provider="SWIGGY",
                        restaurant_id=rest_id,
                        item_id=args.id,
                        name=name,
                        price_paise=price_paise,
                        order_count=0,
                    )
                    self._taste_profile = replace(
                        self._taste_profile,
                        favorite_dishes=(*self._taste_profile.favorite_dishes, new_fav),
                    )
                if self._on_save_favorite is not None:
                    await self._on_save_favorite(
                        "dish",
                        {
                            "restaurant_id": rest_id,
                            "item_id": args.id,
                            "name": name,
                            "price_paise": price_paise,
                        },
                    )
                return f"Saved {wrap_untrusted_text(name, field='dish_name')} as a favorite dish."

            # kind == "restaurant"
            rest_pool: list[dict[str, Any]] = list(self._last_searched_restaurants)
            if self._all_restaurants:
                rest_pool.extend(self._all_restaurants)
            if self._last_order_restaurant is not None:
                rest_pool.append(self._last_order_restaurant)
            match_rest = next((r for r in rest_pool if str(r.get("id") or "") == args.id), None)
            if match_rest is None and self._current_menu_restaurant_id == args.id:
                match_rest = {"id": args.id, "name": args.id}
            if match_rest is None:
                return (
                    f"Tool error: restaurant id '{_clean_ref(args.id)}' is not in the last fetched menu or order."
                )
            rest_name = str(match_rest.get("name") or args.id)
            if not any(r.restaurant_id == args.id for r in self._taste_profile.favorite_restaurants):
                new_rest = FavoriteRestaurantRef(
                    provider="SWIGGY",
                    restaurant_id=args.id,
                    name=rest_name,
                )
                self._taste_profile = replace(
                    self._taste_profile,
                    favorite_restaurants=(*self._taste_profile.favorite_restaurants, new_rest),
                )
            if self._on_save_favorite is not None:
                await self._on_save_favorite(
                    "restaurant",
                    {"restaurant_id": args.id, "name": rest_name},
                )
            return f"Saved {wrap_untrusted_text(rest_name, field='restaurant_name')} as a favorite restaurant."

        if tool_name == "set_preference":
            assert isinstance(args, SetPreferenceArgs)
            if not args.confirmed:
                return (
                    f"Read-back required before saving: ask the user to confirm setting "
                    f"{args.field} to {args.value}, then call set_preference with confirmed=True."
                )
            self._apply_preference_to_profile(args.field, args.value)
            if self._on_save_preference is not None:
                ok = await self._on_save_preference(args.field, args.value)
                if not ok:
                    return "Preference noted for this session, but could not be saved right now."
            return f"Saved {args.field}={args.value}."

        # request_checkout: summary only, never places an order
        cart = await self._provider.get_cart()
        self._checkout_state.issue_confirm_token(cart)
        return f"{render_cart_summary(cart)} Tap Confirm in the app to place the order."

    def _apply_preference_to_profile(self, field: str, value: str) -> None:
        if field == "diet":
            self._taste_profile = replace(self._taste_profile, diet=value)
        elif field == "spice_level":
            self._taste_profile = replace(self._taste_profile, spice_level=value)
        elif field == "allergies":
            parts = tuple(p.strip() for p in value.split(",") if p.strip())
            self._taste_profile = replace(self._taste_profile, allergies=parts)
        elif field == "cuisines":
            parts = tuple(p.strip() for p in value.split(",") if p.strip())
            self._taste_profile = replace(self._taste_profile, cuisines=parts)
        elif field == "budget_max_inr":
            self._taste_profile = replace(self._taste_profile, budget_max_paise=int(value) * 100)
        elif field == "dislikes":
            parts = tuple(p.strip() for p in value.split(",") if p.strip())
            self._taste_profile = replace(self._taste_profile, dislikes=parts)
