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
from menu_match import match_menu_item
from recommender import (
    FavoriteDishRef,
    FavoriteRestaurantRef,
    TasteProfile,
    check_safety_conflict,
    recommend_dishes,
    recommend_restaurants,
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
    GetLastOrderArgs,
    GetMenuArgs,
    GetPairingsArgs,
    GetPastOrdersArgs,
    GetRecommendationsArgs,
    GetUsualOrderArgs,
    SaveFavoriteArgs,
    SearchRestaurantsArgs,
    SetPreferenceArgs,
)
from untrusted import PLACEHOLDER, sanitize_untrusted_text, wrap_untrusted_text

logger = logging.getLogger("speak2eat.tools")

_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,40}$")


def _should_log_tool_results() -> bool:
    return get_agent_settings().is_dev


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
        profile_loaded: bool = True,
        on_save_favorite: Callable[[str, dict[str, Any]], Awaitable[bool]] | None = None,
        on_save_preference: Callable[[str, str], Awaitable[bool]] | None = None,
        on_reload_preferences: Callable[[], Awaitable[bool]] | None = None,
        on_mood_selected: Callable[[str], None] | None = None,
        on_get_last_order: Callable[[], Awaitable[dict[str, Any] | None]] | None = None,
        on_get_usual: Callable[[str | None], Awaitable[dict[str, Any] | None]] | None = None,
        on_get_past_orders: Callable[[str | None], Awaitable[list[dict[str, Any]] | None]] | None = None,
        on_get_order_history: Callable[[], Awaitable[list[dict[str, Any]] | None]] | None = None,
        on_get_pairings: Callable[[str, str | None], Awaitable[list[dict[str, Any]] | None]] | None = None,
    ) -> None:
        self._provider = provider
        self._checkout_state = checkout_state
        self._taste_profile: TasteProfile = taste_profile or TasteProfile()
        self._profile_loaded: bool = profile_loaded
        self._on_save_favorite = on_save_favorite
        self._on_save_preference = on_save_preference
        self._on_reload_preferences = on_reload_preferences
        self._on_mood_selected = on_mood_selected
        self._on_get_last_order = on_get_last_order
        self._on_get_usual = on_get_usual
        self._on_get_past_orders = on_get_past_orders
        self._on_get_order_history = on_get_order_history
        self._on_get_pairings = on_get_pairings
        self._calls_this_turn = 0
        self._all_restaurants: list[dict[str, Any]] | None = None
        self._last_searched_restaurants: list[dict[str, Any]] = []
        self._current_menu_restaurant_id: str | None = None
        self._current_menu_items: list[dict[str, Any]] = []
        self._menus_by_restaurant: dict[str, list[dict[str, Any]]] = {}
        self._known_items: dict[str, dict[str, Any]] = {}
        self._last_order_restaurant: dict[str, Any] | None = None
        self._last_order_items: list[dict[str, Any]] = []
        self._last_placed_order: dict[str, Any] | None = None
        self._active_rec_request: dict[str, Any] = {}
        self._offered_restaurant_ids: set[str] = set()
        self._over_budget_warned: bool = False

    @property
    def taste_profile(self) -> TasteProfile:
        """Return the current session-cached TasteProfile."""
        return self._taste_profile

    @property
    def calls_this_turn(self) -> int:
        """Return the number of tool calls executed in the current turn."""
        return self._calls_this_turn

    @property
    def profile_loaded(self) -> bool:
        """Return True iff the user's saved profile has loaded at least once."""
        return self._profile_loaded

    def set_profile_loaded(self, loaded: bool) -> None:
        """Update whether the user's saved profile has ever loaded."""
        self._profile_loaded = loaded

    def clear_discovery_state(self) -> None:
        """Clear leftover recommendation filters, offered restaurants, search results, and budget warning flag."""
        self._active_rec_request.clear()
        self._offered_restaurant_ids.clear()
        self._last_searched_restaurants.clear()
        self._over_budget_warned = False

    def _budget_warning_for_cart(self, cart: dict[str, Any]) -> str:
        """Return a one-time over-budget warning when cart total first exceeds budget_max_paise.

        Always compares integer paise on both sides. Never blocks adding or ordering.
        Resets once the cart is back within budget so a later crossing warns once again.
        """
        max_paise = self._taste_profile.budget_max_paise
        if max_paise is None or max_paise <= 0:
            self._over_budget_warned = False
            return ""
        total_paise = int(cart.get("total_paise", 0)) if "total_paise" in cart else int(round(float(cart.get("total", 0)) * 100))
        if total_paise <= max_paise:
            self._over_budget_warned = False
            return ""
        if self._over_budget_warned:
            return ""
        self._over_budget_warned = True
        over_paise = total_paise - max_paise
        return (
            f" Warning: cart total is {_format_paise_rupees(over_paise)} rupees over your "
            f"maximum budget of {_format_paise_rupees(max_paise)} rupees. Mention this once; do not block ordering."
        )

    def _format_preferences_readout(self) -> str:
        """Format all saved preference fields cleanly for the LLM."""
        p = self._taste_profile
        diet = p.diet or "not set"
        spice = p.spice_level or "not set"
        allergies = ", ".join(p.allergies) if p.allergies else "none"
        dislikes = ", ".join(p.dislikes) if p.dislikes else "none"
        cuisines = ", ".join(p.cuisines) if p.cuisines else "not set"
        if p.budget_min_paise is not None or p.budget_max_paise is not None:
            lo = _format_paise_rupees(p.budget_min_paise) if p.budget_min_paise is not None else "0"
            hi = _format_paise_rupees(p.budget_max_paise) if p.budget_max_paise is not None else "any"
            budget = f"{lo}-{hi} rupees"
        else:
            budget = "not set"
        return (
            f"Saved preferences: diet={diet}; allergies={allergies}; dislikes={dislikes}; "
            f"spice_level={spice}; cuisines={cuisines}; budget={budget}."
        )

    def set_taste_profile(self, profile: TasteProfile) -> None:
        """Update the session-cached TasteProfile."""
        self._taste_profile = profile

    def record_order_context(
        self,
        cart: dict[str, Any],
        *,
        total_paise: int | None = None,
        placed_at: str | None = None,
        status: str = "SIMULATED",
    ) -> None:
        """Record the latest verified order for save_favorite and same-session get_last_order."""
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
        norm_status = status.strip().upper()
        if (
            rest_id
            and isinstance(items, list)
            and items
            and norm_status in {"SIMULATED", "PLACED"}
        ):
            resolved_total = (
                int(total_paise)
                if isinstance(total_paise, int) and not isinstance(total_paise, bool)
                else int(cart.get("total_paise", 0))
            )
            self._last_placed_order = {
                "provider": str(cart.get("provider") or "SWIGGY").upper(),
                "status": norm_status,
                "restaurantId": rest_id,
                "restaurantName": rest_name,
                "totalPaise": resolved_total,
                "placedAt": placed_at or "",
                "items": [
                    {
                        "itemId": str(i.get("id") or ""),
                        "name": str(i.get("name") or ""),
                        "quantity": int(i.get("quantity", i.get("qty", 1))),
                    }
                    for i in items
                    if isinstance(i, dict) and i.get("id")
                ],
            }

    async def _load_ordered_sets(self) -> tuple[set[str], set[str]] | None:
        """Return (ordered_restaurant_ids, ordered_item_ids) from successful orders, or None on failure.

        Only counts orders with status SIMULATED or PLACED (when status is provided).
        Never treats a lookup failure as empty history.
        """
        if self._on_get_order_history is not None:
            try:
                orders = await self._on_get_order_history()
            except Exception:  # noqa: BLE001
                return None
        elif self._on_get_past_orders is not None:
            try:
                orders = await self._on_get_past_orders(None)
            except Exception:  # noqa: BLE001
                return None
        else:
            return None
        if orders is None:
            return None

        rest_ids: set[str] = set()
        item_ids: set[str] = set()
        all_orders = list(orders)
        if self._last_placed_order is not None:
            all_orders.append(self._last_placed_order)

        for order in all_orders:
            if not isinstance(order, dict):
                continue
            raw_status = str(order.get("status") or "").strip().upper()
            if raw_status and raw_status not in {"SIMULATED", "PLACED"}:
                continue
            raw_items = [i for i in (order.get("items") or []) if isinstance(i, dict)]
            if not raw_items:
                continue
            rid = str(order.get("restaurantId") or order.get("restaurant_id") or "").strip()
            if rid:
                rest_ids.add(rid)
            for item in raw_items:
                iid = str(item.get("itemId") or item.get("item_id") or item.get("id") or "").strip()
                if iid:
                    item_ids.add(iid)
        return rest_ids, item_ids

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

    def _record_known_items(
        self,
        items: list[dict[str, Any]],
        *,
        restaurant_id: str | None = None,
    ) -> None:
        """Index shown items by item_id -> {id, name, restaurant_id} for cross-restaurant add_to_cart."""
        for item in items:
            if not isinstance(item, dict):
                continue
            iid = str(item.get("id") or item.get("item_id") or item.get("itemId") or "").strip()
            rid = str(item.get("restaurant_id") or item.get("restaurantId") or restaurant_id or "").strip()
            name = str(item.get("name") or "").strip()
            if iid and rid:
                self._known_items[iid] = {
                    "id": iid,
                    "name": name,
                    "restaurant_id": rid,
                }

    async def resolve_item(self, ref: str) -> tuple[str | None, str | None]:
        """Resolve an item id or name against the current menu, then any item shown this session."""
        if self._current_menu_restaurant_id is not None and self._current_menu_items:
            resolved_id, err = _resolve_from_candidates(
                ref, self._current_menu_items, kind="item"
            )
            if err is None and resolved_id is not None and _ID_RE.match(resolved_id):
                return resolved_id, None

        if self._known_items:
            resolved_id, err = _resolve_from_candidates(
                ref, list(self._known_items.values()), kind="item"
            )
            if err is None and resolved_id is not None and _ID_RE.match(resolved_id):
                return resolved_id, None

        if self._current_menu_restaurant_id is None and not self._known_items:
            return (
                None,
                "Tool error: no menu has been fetched this session. Call get_menu first (lookup error, not unavailable).",
            )
        cleaned = _clean_ref(ref)
        if self._current_menu_items:
            options = ", ".join(
                f"{c.get('id', '')}: {c.get('name', '')}" for c in self._current_menu_items[:8]
            )
            return (
                None,
                f"Tool error: unknown item '{cleaned}'. Valid options: {options} "
                "(lookup error, not an unavailable item; call get_menu for its restaurant first).",
            )
        return (
            None,
            f"Tool error: could not find item '{cleaned}' in the current menu or previously shown items. "
            "This is a lookup error, not an unavailable item; call get_menu for its restaurant first.",
        )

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
            if not args.query.strip() and not args.cuisine:
                self._all_restaurants = list(rows)
            limit_rows = rows if args.list_all else rows[:5]
            formatted = []
            cuisines_seen: list[str] = []
            for r in rows:
                raw_cuisines = r.get("cuisines") if r.get("cuisines") is not None else r.get("cuisine", "")
                if isinstance(raw_cuisines, (list, tuple)):
                    for c in raw_cuisines:
                        cs = str(c).strip()
                        if cs and cs not in cuisines_seen:
                            cuisines_seen.append(cs)
                else:
                    for part in str(raw_cuisines).split(","):
                        cs = part.strip()
                        if cs and cs not in cuisines_seen:
                            cuisines_seen.append(cs)
            for r in limit_rows:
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
                avail_seen: list[str] = []
                for r in self._all_restaurants:
                    c_val = str(r.get("cuisines") or r.get("cuisine") or "").strip()
                    if c_val and c_val not in avail_seen:
                        avail_seen.append(c_val)
                cuisine_label = args.cuisine or "any"
                avail = ", ".join(avail_seen) if avail_seen else "none"
                return (
                    f"No restaurants found for '{args.query}' (cuisine: {cuisine_label}). "
                    f"Available cuisines: {avail}."
                )
            body = "; ".join(formatted)
            if args.list_all:
                cuisines_summary = ", ".join(cuisines_seen) if cuisines_seen else "none"
                return (
                    f"All restaurants ({len(rows)} total, names and cuisines only; "
                    f"give dishes and prices only when the user picks one): {body}. "
                    f"Available cuisines: {cuisines_summary}."
                )
            if len(rows) > len(limit_rows):
                return (
                    f"{body}. (Showing {len(limit_rows)} of {len(rows)}; "
                    f"call search_restaurants with list_all=True to list all restaurants and cuisines.)"
                )
            return body

        if tool_name == "get_menu":
            assert isinstance(args, GetMenuArgs)
            resolved_id, err = await self.resolve_restaurant(args.restaurant_id)
            if err is not None or resolved_id is None:
                return err or "Tool error: unknown restaurant."
            items = await self._provider.get_menu(resolved_id)
            self._current_menu_restaurant_id = resolved_id
            self._current_menu_items = list(items)
            self._menus_by_restaurant[resolved_id] = list(items)
            self._record_known_items(items, restaurant_id=resolved_id)
            formatted = []
            for item in items[:15]:
                price_str = _format_paise_rupees(int(item["price_paise"])) if "price_paise" in item else str(item.get("price", 0))
                raw_diet = item.get("diet")
                if isinstance(raw_diet, str) and raw_diet.strip():
                    diet_str = raw_diet.strip().lower()
                elif item.get("veg") is True:
                    diet_str = "veg"
                elif item.get("veg") is False:
                    diet_str = "non_veg"
                else:
                    diet_str = "unknown"
                raw_allergens = item.get("allergens")
                if isinstance(raw_allergens, (list, tuple)):
                    allergens_str = ",".join(str(a) for a in raw_allergens) if raw_allergens else "none"
                else:
                    allergens_str = "unknown"
                extras = [
                    f"id={item.get('id', '')}",
                    f"price={price_str}",
                    f"diet={diet_str}",
                    f"allergens={allergens_str}",
                ]
                if item.get("available") is False:
                    extras.append("available=false")
                if item.get("vegan") is True:
                    extras.append("vegan=true")
                if item.get("jain") is True:
                    extras.append("jain=true")
                formatted.append(
                    f"{wrap_untrusted_text(str(item.get('name', '')), field='dish_name')} "
                    f"({', '.join(extras)})"
                )
            return "; ".join(formatted) if formatted else "No menu items found."

        if tool_name == "add_to_cart":
            assert isinstance(args, CartItemAddArgs)
            if not self._profile_loaded:
                return (
                    "Cannot add items because your saved dietary preferences and allergies "
                    "couldn't be loaded right now. Please ask me to retry loading your preferences."
                )
            resolved_id, err = await self.resolve_item(args.item_id)
            if err is not None or resolved_id is None:
                return err or "Tool error: could not find item (lookup error, not unavailable)."

            # Determine the item's own restaurant and verify against its fresh live menu
            known_entry = self._known_items.get(resolved_id)
            item_rest_id = (
                str(known_entry.get("restaurant_id") or "")
                if known_entry is not None
                else ""
            )
            menu_item = next(
                (i for i in self._current_menu_items if str(i.get("id") or "") == resolved_id),
                None,
            )
            if menu_item is not None and not item_rest_id:
                item_rest_id = str(menu_item.get("restaurant_id") or self._current_menu_restaurant_id or "")

            if item_rest_id and (menu_item is None or str(menu_item.get("restaurant_id") or "") != item_rest_id):
                try:
                    live_menu = await self._provider.get_menu(item_rest_id)
                except Exception:  # noqa: BLE001
                    return (
                        f"Tool error: could not load the live menu for restaurant '{item_rest_id}'. "
                        "This is a lookup error, not an unavailable item."
                    )
                self._menus_by_restaurant[item_rest_id] = list(live_menu)
                self._record_known_items(live_menu, restaurant_id=item_rest_id)
                menu_item = next(
                    (i for i in live_menu if str(i.get("id") or "") == resolved_id),
                    None,
                )
                if menu_item is None:
                    return (
                        f"Tool error: could not find item '{resolved_id}' on restaurant '{item_rest_id}' menu. "
                        "This is a lookup error, not an unavailable item."
                    )

            if menu_item is not None:
                conflict = check_safety_conflict(
                    menu_item,
                    self._taste_profile,
                    check_availability=True,
                )
                if conflict is not None:
                    item_name = wrap_untrusted_text(str(menu_item.get("name") or resolved_id), field="dish_name")
                    return (
                        f"Cannot add {item_name} to the cart because it {conflict}. "
                        "Explain this reason to the user."
                    )
            current_cart = await self._provider.get_cart()
            current_items = current_cart.get("items", [])
            cart_rest_id = str(current_cart.get("restaurant_id") or "")
            if current_items and item_rest_id and cart_rest_id and cart_rest_id != item_rest_id:
                cart_rest_name = wrap_untrusted_text(
                    str(current_cart.get("restaurant_name") or cart_rest_id),
                    field="restaurant_name",
                )
                return (
                    f"Cannot add this item because your cart already has items from {cart_rest_name}. "
                    "Ask the user before replacing or clearing the cart, and never clear it silently."
                )
            existing_ids = {str(i.get("id", "")) for i in current_items}
            if resolved_id not in existing_ids and len(current_items) >= MAX_ITEMS_PER_CART:
                raise ValueError(f"Cart cannot exceed {MAX_ITEMS_PER_CART} distinct items")
            updated = await self._provider.add_to_cart(resolved_id, args.quantity)
            self._checkout_state.invalidate_on_cart_change(updated)
            return _format_cart_result(updated) + self._budget_warning_for_cart(updated)

        if tool_name == "remove_from_cart":
            assert isinstance(args, CartItemRemoveArgs)
            resolved_id, err = await self.resolve_item(args.item_id)
            if err is not None or resolved_id is None:
                return err or "Tool error: unknown item."
            updated = await self._provider.remove_from_cart(resolved_id)
            self._checkout_state.invalidate_on_cart_change(updated)
            return _format_cart_result(updated) + self._budget_warning_for_cart(updated)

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
            return _format_cart_result(updated) + self._budget_warning_for_cart(updated)

        if tool_name == "get_cart":
            cart = await self._provider.get_cart()
            return _format_cart_result(cart) + self._budget_warning_for_cart(cart)

        if tool_name == "get_recommendations":
            assert isinstance(args, GetRecommendationsArgs)
            if not self._profile_loaded:
                return (
                    "Your saved dietary preferences and allergies couldn't be loaded right now, "
                    "so I can't present dishes as safe yet. Please ask me to retry loading your preferences."
                )
            if args.reset_filters:
                self._active_rec_request.clear()
                self._offered_restaurant_ids.clear()

            # Check whether structured discovery/constraint mode applies
            has_new_structured = any(
                val is not None
                for val in (
                    args.new_only,
                    args.restaurant_count,
                    args.dishes_per_restaurant,
                    args.cuisine,
                    args.distinct_cuisines,
                    args.spice,
                    args.diet,
                )
            )
            # Only inherit sticky filters on explicit follow-ups (exclude_already_offered=True)
            # or when continuing with structured filters. A fresh mood/restaurant_id call clears leftovers.
            if not has_new_structured and not args.exclude_already_offered and (args.restaurant_id or args.mood):
                self._active_rec_request.clear()
                self._offered_restaurant_ids.clear()

            if has_new_structured or args.exclude_already_offered:
                # Merge explicit args into sticky active request (omitted/None keeps prior value)
                for key in (
                    "mood",
                    "new_only",
                    "restaurant_count",
                    "dishes_per_restaurant",
                    "cuisine",
                    "distinct_cuisines",
                    "spice",
                    "diet",
                ):
                    val = getattr(args, key)
                    if val is not None:
                        self._active_rec_request[key] = val

                eff_mood = self._active_rec_request.get("mood")
                if eff_mood is not None and self._on_mood_selected is not None:
                    self._on_mood_selected(eff_mood)
                eff_new_only = self._active_rec_request.get("new_only")
                eff_rest_count = int(self._active_rec_request.get("restaurant_count") or 3)
                eff_dishes_per_rest = int(self._active_rec_request.get("dishes_per_restaurant") or 2)
                eff_cuisine = self._active_rec_request.get("cuisine")
                eff_distinct = bool(self._active_rec_request.get("distinct_cuisines") or False)
                eff_spice = self._active_rec_request.get("spice")
                eff_diet = self._active_rec_request.get("diet")

                # Fail closed: never treat everything as new if order history can't be loaded
                ordered_rest_ids: set[str] = set()
                ordered_item_ids: set[str] = set()
                if eff_new_only in {"restaurants", "dishes"}:
                    ordered_sets = await self._load_ordered_sets()
                    if ordered_sets is None:
                        return (
                            "I can't check your order history right now, so I can't tell "
                            "which restaurants or dishes are new to you."
                        )
                    ordered_rest_ids, ordered_item_ids = ordered_sets

                if args.restaurant_id:
                    resolved_rid, err = await self.resolve_restaurant(args.restaurant_id)
                    if err is not None or resolved_rid is None:
                        return err or "Tool error: unknown restaurant."
                    if self._all_restaurants is None:
                        self._all_restaurants = await self._provider.search_restaurants("", None)
                    all_rests = [r for r in self._all_restaurants if str(r.get("id") or "") == resolved_rid]
                else:
                    if self._all_restaurants is None:
                        self._all_restaurants = await self._provider.search_restaurants("", None)
                    all_rests = list(self._all_restaurants)

                menus_map: dict[str, list[dict[str, Any]]] = {}
                for r in all_rests:
                    rid = str(r.get("id") or "").strip()
                    if not rid:
                        continue
                    if eff_new_only == "restaurants" and rid in ordered_rest_ids:
                        continue
                    try:
                        menu_items = await self._provider.get_menu(rid)
                    except Exception as exc:  # noqa: BLE001
                        logger.debug("Skipping menu fetch for restaurant %s: %s", rid, type(exc).__name__)
                        continue
                    menus_map[rid] = list(menu_items)
                    self._menus_by_restaurant[rid] = list(menu_items)
                    self._record_known_items(menu_items, restaurant_id=rid)

                excluded_ids = (
                    set(self._offered_restaurant_ids)
                    if args.exclude_already_offered
                    else set()
                )
                rec_result = recommend_restaurants(
                    all_rests,
                    menus_map,
                    self._taste_profile,
                    ordered_restaurant_ids=ordered_rest_ids,
                    ordered_item_ids=ordered_item_ids,
                    excluded_restaurant_ids=excluded_ids,
                    new_only=eff_new_only,
                    restaurant_count=eff_rest_count,
                    dishes_per_restaurant=eff_dishes_per_rest,
                    cuisine=eff_cuisine,
                    distinct_cuisines=eff_distinct,
                    spice=eff_spice,
                    diet=eff_diet,
                    mood=eff_mood,
                )
                for group in rec_result.groups:
                    self._offered_restaurant_ids.add(group.restaurant_id)
                    self._record_known_items(
                        [
                            {
                                "id": d.item_id,
                                "name": d.name,
                                "restaurant_id": d.restaurant_id,
                            }
                            for d in group.dishes
                        ]
                    )

                if not rec_result.groups:
                    if rec_result.all_matching_already_offered:
                        return (
                            "No other matching restaurants are left besides the ones already offered "
                            "for your current request."
                        )
                    reason_text = (
                        f" Reason: {'; '.join(rec_result.reasons)}."
                        if rec_result.reasons
                        else ""
                    )
                    return f"No matching restaurants found.{reason_text} Never fill the list with old orders."

                parts: list[str] = []
                for group in rec_result.groups:
                    cuisines_str = ", ".join(group.cuisines) if group.cuisines else "other"
                    dish_parts = [
                        f"{wrap_untrusted_text(d.name, field='dish_name')} "
                        f"(id={d.item_id}, price={_format_paise_rupees(d.price_paise)}, "
                        f"spice={d.spice}, diet={d.diet}, allergen_status={d.allergen_status})"
                        for d in group.dishes
                    ]
                    parts.append(
                        f"{wrap_untrusted_text(group.name, field='restaurant_name')} "
                        f"(restaurant_id={group.restaurant_id}, "
                        f"cuisines={wrap_untrusted_text(cuisines_str, field='cuisines')}): "
                        + "; ".join(dish_parts)
                    )
                header = f"Matched {rec_result.matched_count} of {rec_result.requested_count} requested restaurant(s)"
                if eff_new_only == "restaurants":
                    header += " (new restaurants only)"
                elif eff_new_only == "dishes":
                    header += " (new dishes only)"
                footer = ""
                if rec_result.matched_count < rec_result.requested_count and rec_result.reasons:
                    footer = (
                        f" Fewer than {rec_result.requested_count} matched: "
                        f"{'; '.join(rec_result.reasons)}. Do not fill with old orders."
                    )
                elif rec_result.reasons:
                    footer = f" Note: {'; '.join(rec_result.reasons)}."
                return f"{header}: " + " | ".join(parts) + "." + footer

            if args.mood is not None and self._on_mood_selected is not None:
                self._on_mood_selected(args.mood)

            # Build candidate pool: history + live menus (favorites, recent orders, current search)
            rest_ids_to_fetch: list[str] = []
            if args.restaurant_id:
                resolved_rid, err = await self.resolve_restaurant(args.restaurant_id)
                if err is not None or resolved_rid is None:
                    return err or "Tool error: unknown restaurant."
                rest_ids_to_fetch.append(resolved_rid)
            else:
                for fav_r in self._taste_profile.favorite_restaurants[:2]:
                    if fav_r.restaurant_id and fav_r.restaurant_id not in rest_ids_to_fetch:
                        rest_ids_to_fetch.append(fav_r.restaurant_id)
                if self._last_order_restaurant and self._last_order_restaurant.get("id"):
                    rid = str(self._last_order_restaurant["id"])
                    if rid not in rest_ids_to_fetch:
                        rest_ids_to_fetch.append(rid)
                for r in self._last_searched_restaurants[:3]:
                    rid = str(r.get("id") or "")
                    if rid and rid not in rest_ids_to_fetch:
                        rest_ids_to_fetch.append(rid)
                if not rest_ids_to_fetch and not self._current_menu_items:
                    restaurants = await self._provider.search_restaurants("", None)
                    for r in restaurants[:3]:
                        rid = str(r.get("id") or "")
                        if rid and rid not in rest_ids_to_fetch:
                            rest_ids_to_fetch.append(rid)

            candidates_by_id: dict[str, dict[str, Any]] = {}
            for item in self._current_menu_items:
                iid = str(item.get("id") or "")
                if iid and (not args.restaurant_id or str(item.get("restaurant_id") or "") in rest_ids_to_fetch):
                    candidates_by_id[iid] = item

            for rid in rest_ids_to_fetch[:3]:
                if rid == self._current_menu_restaurant_id and self._current_menu_items:
                    continue
                try:
                    menu_items = await self._provider.get_menu(rid)
                except Exception as exc:  # noqa: BLE001
                    logger.debug("Skipping menu fetch for restaurant %s: %s", rid, type(exc).__name__)
                    continue
                for item in menu_items:
                    iid = str(item.get("id") or "")
                    if iid and iid not in candidates_by_id:
                        candidates_by_id[iid] = item
                self._menus_by_restaurant[rid] = list(menu_items)
                self._record_known_items(menu_items, restaurant_id=rid)

            # Also track history IDs for familiar vs new split
            history_item_ids: set[str] = {d.item_id for d in self._taste_profile.favorite_dishes}
            for order_item in self._last_order_items:
                oid = str(order_item.get("id") or "")
                if oid:
                    history_item_ids.add(oid)

            # Pairing bonus from current cart items if available
            pairing_counts: dict[str, int] = {}
            if self._on_get_pairings is not None:
                try:
                    cart = await self._provider.get_cart()
                    cart_items = cart.get("items") or []
                    for ci in cart_items[:2]:
                        cid = str(ci.get("id") or "")
                        if not cid:
                            continue
                        pairs = await self._on_get_pairings(cid, args.restaurant_id)
                        for p in pairs or []:
                            pid = str(p.get("itemId") or p.get("item_id") or "")
                            cnt = int(p.get("coOccurrenceCount") or p.get("co_occurrence_count") or 0)
                            if pid and cnt >= 2:
                                pairing_counts[pid] = max(pairing_counts.get(pid, 0), cnt)
                except Exception as exc:  # noqa: BLE001
                    logger.debug("Pairing lookup skipped: %s", type(exc).__name__)

            recs = recommend_dishes(
                list(candidates_by_id.values()),
                self._taste_profile,
                mood=args.mood,
                pairing_counts=pairing_counts or None,
                history_item_ids=history_item_ids,
                limit=2,
            )
            if not recs:
                reasons = [
                    check_safety_conflict(item, self._taste_profile, check_availability=True)
                    for item in candidates_by_id.values()
                ]
                if any(r and "unknown allergen" in r.lower() for r in reasons):
                    return (
                        "No matching dishes found because some items have unknown allergen "
                        "information and were excluded as unsafe for your allergy."
                    )
                return "No matching dishes found within your dietary preferences and budget."
            self._record_known_items(
                [
                    {
                        "id": rec.item_id,
                        "name": rec.name,
                        "restaurant_id": rec.restaurant_id,
                    }
                    for rec in recs
                ]
            )
            formatted_recs = [
                f"{wrap_untrusted_text(rec.name, field='dish_name')} "
                f"(id={rec.item_id}, restaurant_id={rec.restaurant_id}, "
                f"price={_format_paise_rupees(rec.price_paise)}, reason={rec.reason_code}, "
                f"pick={'familiar' if rec.is_familiar else 'new'}, "
                f"allergen_status={rec.allergen_status})"
                for rec in recs
            ]
            return "; ".join(formatted_recs)

        if tool_name == "get_last_order":
            assert isinstance(args, GetLastOrderArgs)
            from datetime import UTC, datetime

            def _parse_ts(raw: object) -> datetime:
                if not isinstance(raw, str) or not raw.strip():
                    return datetime.min.replace(tzinfo=UTC)
                try:
                    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
                except ValueError:
                    return datetime.min.replace(tzinfo=UTC)

            backend_failed = False
            backend_order: dict[str, Any] | None = None
            if self._on_get_last_order is None:
                backend_failed = True
            else:
                try:
                    resp = await self._on_get_last_order()
                except Exception:  # noqa: BLE001
                    resp = None
                if resp is None:
                    backend_failed = True
                else:
                    candidate = resp.get("order") if "order" in resp else resp
                    if isinstance(candidate, dict) and candidate.get("status", "").upper() in {"SIMULATED", "PLACED"}:
                        backend_order = candidate

            candidates: list[dict[str, Any]] = []
            if backend_order is not None:
                candidates.append(backend_order)
            if self._last_placed_order is not None:
                candidates.append(self._last_placed_order)

            if not candidates:
                if backend_failed:
                    return "I can't check your last order right now."
                return "No previous order found."

            candidates.sort(key=lambda o: _parse_ts(o.get("placedAt")), reverse=True)
            latest = candidates[0]
            rest_id = str(latest.get("restaurantId") or "").strip()
            rest_name = str(latest.get("restaurantName") or rest_id).strip()
            placed_at = str(latest.get("placedAt") or "")[:10]
            total_paise = int(latest.get("totalPaise") or 0)
            raw_items = latest.get("items") or []

            self._record_known_items(raw_items, restaurant_id=rest_id)
            if not args.repeat:
                items_str = ", ".join(
                    f"{wrap_untrusted_text(str(i.get('name') or ''), field='dish_name')} x{int(i.get('quantity') or 1)}"
                    for i in raw_items
                    if isinstance(i, dict)
                )
                return (
                    f"Last order from {wrap_untrusted_text(rest_name, field='restaurant_name')} "
                    f"({placed_at}, restaurant_id={rest_id}, status={latest.get('status')}): "
                    f"{items_str}. total_rupees={_format_paise_rupees(total_paise)}."
                )

            # repeat=True: fetch fresh live menu and recheck availability, price, diet, and allergies
            try:
                live_menu = await self._provider.get_menu(rest_id)
            except Exception:  # noqa: BLE001
                return (
                    f"Could not load the live menu for "
                    f"{wrap_untrusted_text(rest_name, field='restaurant_name')} right now."
                )

            self._current_menu_restaurant_id = rest_id
            self._current_menu_items = list(live_menu)
            self._menus_by_restaurant[rest_id] = list(live_menu)
            self._record_known_items(live_menu, restaurant_id=rest_id)

            cart_note = ""
            try:
                current_cart = await self._provider.get_cart()
                cart_rest_id = str(current_cart.get("restaurant_id") or "")
                if current_cart.get("items") and cart_rest_id and cart_rest_id != rest_id:
                    cart_rest_name = wrap_untrusted_text(
                        str(current_cart.get("restaurant_name") or cart_rest_id),
                        field="restaurant_name",
                    )
                    cart_note = (
                        f" Your cart currently has items from {cart_rest_name}; "
                        "ask before replacing the cart and never clear it silently."
                    )
            except Exception:  # noqa: BLE001
                pass

            allowed_parts: list[str] = []
            blocked_parts: list[str] = []
            for stored in raw_items:
                if not isinstance(stored, dict):
                    continue
                qty = int(stored.get("quantity") or 1)
                stored_name = str(stored.get("name") or "")
                stored_id = str(stored.get("item_id") or stored.get("itemId") or "")
                match = match_menu_item(
                    {"item_id": stored_id, "name": stored_name},
                    live_menu,
                    restaurant_id=rest_id,
                )
                live_item = match["menu_item"]
                if match["status"] != "exact" or live_item is None:
                    blocked_parts.append(
                        f"{wrap_untrusted_text(stored_name, field='dish_name')} (unavailable)"
                    )
                    continue
                conflict = check_safety_conflict(
                    live_item, self._taste_profile, check_availability=True
                )
                if conflict is not None:
                    blocked_parts.append(
                        f"{wrap_untrusted_text(str(live_item.get('name') or stored_name), field='dish_name')} ({conflict})"
                    )
                    continue
                live_id = str(live_item.get("id") or "")
                live_price = int(live_item.get("price_paise", 0))
                allowed_parts.append(
                    f"{wrap_untrusted_text(str(live_item.get('name') or stored_name), field='dish_name')} "
                    f"x{qty} (id={live_id}, price={_format_paise_rupees(live_price)})"
                )

            sections: list[str] = [
                f"Repeat last order from {wrap_untrusted_text(rest_name, field='restaurant_name')} "
                f"({placed_at}, restaurant_id={rest_id}):"
            ]
            if allowed_parts:
                sections.append("Allowed: " + "; ".join(allowed_parts) + ".")
            if blocked_parts:
                sections.append("Blocked: " + "; ".join(blocked_parts) + ".")
            sections.append(
                "Ask the user to confirm before adding only the allowed items at current prices with original quantities."
                + cart_note
            )
            return " ".join(sections)

        if tool_name == "get_usual_order":
            assert isinstance(args, GetUsualOrderArgs)
            if self._on_get_usual is None:
                return "I can't check your history right now."
            try:
                usual = await self._on_get_usual(args.restaurant_name)
            except Exception:  # noqa: BLE001
                return "I can't check your history right now."
            if usual is None:
                return "I can't check your history right now."
            confidence = str(usual.get("confidence") or "none")
            rest_id = str(usual.get("restaurantId") or "").strip()
            rest_name = str(usual.get("restaurantName") or "").strip()
            raw_items = usual.get("items") or []
            if confidence == "none" or not rest_id or not raw_items:
                return "No usual order found yet."

            # Always fetch fresh live menu for current price and availability
            try:
                live_menu = await self._provider.get_menu(rest_id)
            except Exception:  # noqa: BLE001
                return f"Could not load the live menu for {wrap_untrusted_text(rest_name, field='restaurant_name')} right now."

            self._current_menu_restaurant_id = rest_id
            self._current_menu_items = list(live_menu)
            self._menus_by_restaurant[rest_id] = list(live_menu)
            self._record_known_items(live_menu, restaurant_id=rest_id)
            fav_price_by_id = {
                d.item_id: d.price_paise
                for d in self._taste_profile.favorite_dishes
                if d.price_paise > 0
            }

            available_parts: list[str] = []
            fuzzy_parts: list[str] = []
            unavailable_parts: list[str] = []
            for stored in raw_items:
                if not isinstance(stored, dict):
                    continue
                qty = int(stored.get("quantity") or 1)
                stored_name = str(stored.get("name") or "")
                stored_id = str(stored.get("item_id") or stored.get("itemId") or "")
                match = match_menu_item(
                    {"item_id": stored_id, "name": stored_name},
                    live_menu,
                    restaurant_id=rest_id,
                )
                status = match["status"]
                live_item = match["menu_item"]
                if status == "exact" and live_item is not None:
                    live_id = str(live_item.get("id") or "")
                    live_price = int(live_item.get("price_paise", 0))
                    prev_price = fav_price_by_id.get(live_id)
                    price_changed = (
                        live_item.get("price_changed") is True
                        or (prev_price is not None and prev_price != live_price)
                    )
                    changed_flag = ", price_changed=true" if price_changed else ""
                    available_parts.append(
                        f"{wrap_untrusted_text(str(live_item.get('name', stored_name)), field='dish_name')} "
                        f"x{qty} (id={live_id}, price={_format_paise_rupees(live_price)}, "
                        f"status=available{changed_flag})"
                    )
                elif status == "fuzzy" and live_item is not None:
                    live_id = str(live_item.get("id") or "")
                    live_price = int(live_item.get("price_paise", 0))
                    fuzzy_parts.append(
                        f"{wrap_untrusted_text(stored_name, field='dish_name')} -> "
                        f"Did you mean {wrap_untrusted_text(str(live_item.get('name', '')), field='dish_name')}? "
                        f"(id={live_id}, qty={qty}, price={_format_paise_rupees(live_price)}, score={match['score']})"
                    )
                else:
                    unavailable_parts.append(
                        f"{wrap_untrusted_text(stored_name, field='dish_name')} (unavailable)"
                    )

            sections: list[str] = [
                (
                    f"Usual from {wrap_untrusted_text(rest_name, field='restaurant_name')} "
                    f"(restaurant_id={rest_id}, confidence={confidence}, "
                    f"times_ordered={int(usual.get('timesOrdered') or 0)}):"
                )
            ]
            if available_parts:
                sections.append("Available: " + "; ".join(available_parts))
            if fuzzy_parts:
                sections.append("Confirm before adding: " + "; ".join(fuzzy_parts))
            if unavailable_parts:
                sections.append("Unavailable: " + "; ".join(unavailable_parts))
            sections.append("Do not add anything to the cart until the user confirms.")
            return " ".join(sections)

        if tool_name == "get_past_orders":
            assert isinstance(args, GetPastOrdersArgs)
            if self._on_get_past_orders is None:
                return "I can't check your history right now."
            rest_id_filter: str | None = None
            if args.restaurant_name:
                rid, _ = await self.resolve_restaurant(args.restaurant_name)
                if rid:
                    rest_id_filter = rid
            try:
                orders = await self._on_get_past_orders(rest_id_filter)
            except Exception:  # noqa: BLE001
                return "I can't check your history right now."
            if orders is None:
                return "I can't check your history right now."
            if not orders:
                return "No past orders found."
            lines: list[str] = []
            for order in orders[:5]:
                if not isinstance(order, dict):
                    continue
                rid = str(order.get("restaurantId") or order.get("restaurant_id") or "").strip()
                rname = wrap_untrusted_text(str(order.get("restaurantName") or rid), field="restaurant_name")
                raw_order_items = [i for i in (order.get("items") or []) if isinstance(i, dict)]
                live_menu: list[dict[str, Any]] = []
                if rid:
                    if rid in self._menus_by_restaurant:
                        live_menu = self._menus_by_restaurant[rid]
                    else:
                        try:
                            live_menu = await self._provider.get_menu(rid)
                            self._menus_by_restaurant[rid] = list(live_menu)
                            self._record_known_items(live_menu, restaurant_id=rid)
                        except Exception:  # noqa: BLE001
                            live_menu = []
                item_parts: list[str] = []
                for i in raw_order_items:
                    qty = int(i.get("quantity") or 1)
                    iname = str(i.get("name") or "")
                    iid = str(i.get("itemId") or i.get("item_id") or "").strip()
                    wrapped_name = wrap_untrusted_text(iname, field="dish_name")
                    if live_menu and rid:
                        match = match_menu_item(
                            {"item_id": iid, "name": iname},
                            live_menu,
                            restaurant_id=rid,
                        )
                        live_item = match["menu_item"]
                        if match["status"] == "exact" and live_item is not None:
                            matched_id = str(live_item.get("id") or iid)
                            self._record_known_items([live_item], restaurant_id=rid)
                            item_parts.append(f"{wrapped_name} x{qty} (id={matched_id}, restaurant_id={rid})")
                            continue
                    if iid and rid:
                        self._record_known_items([{"id": iid, "name": iname, "restaurant_id": rid}], restaurant_id=rid)
                        item_parts.append(f"{wrapped_name} x{qty} (id={iid}, restaurant_id={rid}, could not match on current menu)")
                    else:
                        item_parts.append(f"{wrapped_name} x{qty} (could not match on current menu)")
                items_str = ", ".join(item_parts)
                placed_at = str(order.get("placedAt") or "")[:10]
                rest_tag = f", restaurant_id={rid}" if rid else ""
                lines.append(f"{rname} ({placed_at}{rest_tag}): {items_str}")
            return "; ".join(lines) if lines else "No past orders found."

        if tool_name == "get_pairings":
            assert isinstance(args, GetPairingsArgs)
            if self._on_get_pairings is None:
                return "I can't check your history right now."
            try:
                pairs = await self._on_get_pairings(args.item_id, self._current_menu_restaurant_id)
            except Exception:  # noqa: BLE001
                return "I can't check your history right now."
            if pairs is None:
                return "I can't check your history right now."
            if not pairs:
                return "No frequent pairings found for that item."
            formatted_pairs = [
                f"{wrap_untrusted_text(str(p.get('name') or ''), field='dish_name')} "
                f"(id={p.get('itemId', '')}, count={int(p.get('coOccurrenceCount') or 0)})"
                for p in pairs[:5]
                if isinstance(p, dict)
            ]
            return "; ".join(formatted_pairs) if formatted_pairs else "No frequent pairings found for that item."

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

        if tool_name == "get_preferences":
            if self._on_reload_preferences is not None:
                ok = await self._on_reload_preferences()
                if not ok and not self._profile_loaded:
                    return (
                        "I couldn't load your saved preferences right now (profile lookup failed). "
                        "Do not ask about mood; offer to try again."
                    )
            elif not self._profile_loaded:
                return (
                    "I couldn't load your saved preferences right now (profile lookup failed). "
                    "Do not ask about mood; offer to try again."
                )
            return self._format_preferences_readout()

        if tool_name == "set_preference":
            assert isinstance(args, SetPreferenceArgs)
            if not args.confirmed:
                verb = "removing" if args.action == "remove" else "setting"
                return (
                    f"Read-back required before saving: ask the user to confirm {verb} "
                    f"{args.field} ({args.value}), then call set_preference with confirmed=True."
                )
            merged_value = self._apply_preference_to_profile(
                args.field, args.value, action=args.action
            )
            # If preferences change while a cart exists, flag cart as changed (do not silently remove items)
            cart_changed_note = ""
            try:
                cart = await self._provider.get_cart()
                if cart.get("items"):
                    self._checkout_state.last_heard_summary_hash = None
                    self._checkout_state.active_token = None
                    self._checkout_state.awaiting_confirm = False
                    cart_changed_note = (
                        " Your cart may need review after this preference change; "
                        "do not remove items automatically."
                    )
            except Exception as exc:  # noqa: BLE001
                logger.debug("Cart check after preference change failed: %s", type(exc).__name__)
            if self._on_save_preference is not None:
                ok = await self._on_save_preference(args.field, merged_value)
                if not ok:
                    return (
                        "Preference noted for this session, but could not be saved right now."
                        + cart_changed_note
                    )
            return f"Saved {args.field}={merged_value}.{cart_changed_note}"

        # request_checkout: summary only, never places an order
        cart = await self._provider.get_cart()
        self._checkout_state.issue_confirm_token(cart)
        return (
            f"{render_cart_summary(cart)}{self._budget_warning_for_cart(cart)} "
            "Tap Confirm in the app to place the order."
        )

    def _apply_preference_to_profile(
        self, field: str, value: str, *, action: str = "add"
    ) -> str:
        """Apply a preference update using merge semantics for list fields.

        Returns the resulting canonical string value (comma-separated for list fields).
        """
        if field == "diet":
            self._taste_profile = replace(self._taste_profile, diet=value)
            return value
        if field == "spice_level":
            self._taste_profile = replace(self._taste_profile, spice_level=value)
            return value
        if field in {"allergies", "cuisines", "dislikes"}:
            existing = list(getattr(self._taste_profile, field))
            entries = [p.strip() for p in value.split(",") if p.strip()]
            if action == "remove":
                merged = [item for item in existing if item not in entries]
            else:
                merged = list(existing)
                for entry in entries:
                    if entry not in merged:
                        merged.append(entry)
            self._taste_profile = replace(self._taste_profile, **{field: tuple(merged)})
            return ",".join(merged)
        if field == "budget_min_paise":
            self._taste_profile = replace(self._taste_profile, budget_min_paise=int(value))
            return value
        if field == "budget_max_paise":
            self._taste_profile = replace(self._taste_profile, budget_max_paise=int(value))
            return value
        if field == "budget_max_inr":
            self._taste_profile = replace(self._taste_profile, budget_max_paise=int(value) * 100)
            return value
        return value
