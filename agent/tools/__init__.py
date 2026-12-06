"""Allowlisted, schema-validated model tools and mock Swiggy stubs (no real Swiggy)."""

from __future__ import annotations

import logging
import os
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from gate import CheckoutState, render_cart_summary
from tools.mock_provider import (
    VALID_MOCK_SCENARIOS,
    Cart,
    CartItem,
    ItemUnavailableError,
    MockFoodProvider,
    MockScenario,
    OrderResult,
    PlaceOrderRejectedError,
    PlaceOrderTimeoutError,
    PriceChangedError,
    ProviderError,
)
from untrusted import PLACEHOLDER, sanitize_untrusted_text, wrap_untrusted_text

MAX_QUANTITY_PER_ITEM = 10
MAX_ITEMS_PER_CART = 15
MAX_TOOL_CALLS_PER_TURN = 5

logger = logging.getLogger("speak2eat.tools")


def _should_log_tool_results() -> bool:
    return os.getenv("LOG_TOOL_RESULTS", "false").strip().lower() in {"1", "true", "yes"}

ALLOWED_MODEL_TOOLS = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "remove_from_cart",
        "set_cart_item_quantity",
        "get_cart",
        "request_checkout",
    }
)

_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,40}$")


def _normalize_quantity(value: Any) -> int:
    if value is None:
        return 1
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("quantity must be an integer")
    if value <= 0:
        raise ValueError("quantity must be positive")
    if value > MAX_QUANTITY_PER_ITEM:
        raise ValueError(f"quantity cannot exceed {MAX_QUANTITY_PER_ITEM}")
    return value


class _StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchRestaurantsArgs(_StrictArgs):
    query: str = Field(min_length=1, max_length=60)
    cuisine: str | None = Field(default=None, min_length=1, max_length=24)


class GetMenuArgs(_StrictArgs):
    restaurant_id: str = Field(min_length=1, max_length=120)


class CartItemAddArgs(_StrictArgs):
    item_id: str = Field(min_length=1, max_length=120)
    quantity: int = 1

    @field_validator("quantity", mode="before")
    @classmethod
    def _check_qty(cls, value: Any) -> int:
        return _normalize_quantity(value)


class CartItemRemoveArgs(_StrictArgs):
    item_id: str = Field(min_length=1, max_length=120)


class CartItemSetArgs(_StrictArgs):
    item_id: str = Field(min_length=1, max_length=120)
    quantity: int

    @field_validator("quantity", mode="before")
    @classmethod
    def _check_qty(cls, value: Any) -> int:
        return _normalize_quantity(value)


class EmptyArgs(_StrictArgs):
    pass


_TOOL_SCHEMAS: dict[str, type[_StrictArgs]] = {
    "search_restaurants": SearchRestaurantsArgs,
    "get_menu": GetMenuArgs,
    "add_to_cart": CartItemAddArgs,
    "remove_from_cart": CartItemRemoveArgs,
    "set_cart_item_quantity": CartItemSetArgs,
    "get_cart": EmptyArgs,
    "request_checkout": EmptyArgs,
}


class FoodProvider(Protocol):
    """Async protocol for restaurant, menu, cart, and order operations."""

    async def search_restaurants(self, query: str, cuisine: str | None) -> list[dict[str, Any]]: ...
    async def get_menu(self, restaurant_id: str) -> list[dict[str, Any]]: ...
    async def add_to_cart(self, item_id: str, quantity: int) -> Cart: ...
    async def remove_from_cart(self, item_id: str) -> Cart: ...
    async def set_cart_item_quantity(self, item_id: str, quantity: int) -> Cart: ...
    async def get_cart(self) -> Cart: ...
    async def place_order(self, cart: Cart, idempotency_key: str) -> OrderResult: ...


def get_provider(
    provider_enum: str,
    mode: str,
    user_connection: Any = None,
) -> FoodProvider:
    """Return a FoodProvider for the given provider, ordering mode, and user connection."""
    normalized_mode = mode.strip().lower()
    if normalized_mode == "simulated":
        return MockFoodProvider()
    if normalized_mode == "disabled":
        return MockFoodProvider()
    if normalized_mode == "live":
        # SwiggyProvider adapter is the only place that maps Swiggy tool names.
        raise NotImplementedError("Live SwiggyProvider is not implemented yet.")
    raise ValueError(f"Unsupported ordering mode: {mode!r}")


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

    def __init__(self, provider: FoodProvider, checkout_state: CheckoutState) -> None:
        self._provider = provider
        self._checkout_state = checkout_state
        self._calls_this_turn = 0
        self._all_restaurants: list[dict[str, Any]] | None = None
        self._current_menu_restaurant_id: str | None = None
        self._current_menu_items: list[dict[str, Any]] = []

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

        if tool_name == "search_restaurants":
            assert isinstance(args, SearchRestaurantsArgs)
            rows = await self._provider.search_restaurants(args.query, args.cuisine)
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

        # request_checkout: summary only, never places an order
        cart = await self._provider.get_cart()
        self._checkout_state.issue_confirm_token(cart)
        return f"{render_cart_summary(cart)} Tap Confirm in the app to place the order."


__all__ = [
    "ALLOWED_MODEL_TOOLS",
    "MAX_ITEMS_PER_CART",
    "MAX_QUANTITY_PER_ITEM",
    "MAX_TOOL_CALLS_PER_TURN",
    "VALID_MOCK_SCENARIOS",
    "Cart",
    "CartItem",
    "FoodProvider",
    "ItemUnavailableError",
    "MockFoodProvider",
    "MockScenario",
    "OrderResult",
    "PlaceOrderRejectedError",
    "PlaceOrderTimeoutError",
    "PriceChangedError",
    "ProviderError",
    "ToolDispatcher",
    "get_provider",
    "sanitize_tool_description",
]
