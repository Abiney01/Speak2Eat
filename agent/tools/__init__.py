"""Allowlisted, schema-validated model tools and mock Swiggy stubs (no real Swiggy)."""

from __future__ import annotations

import re
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from gate import CheckoutState, render_cart_summary
from tools.mock_provider import MockFoodProvider
from untrusted import PLACEHOLDER, sanitize_untrusted_text, wrap_untrusted_text

MAX_QUANTITY_PER_ITEM = 10
MAX_ITEMS_PER_CART = 15
MAX_TOOL_CALLS_PER_TURN = 5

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
    restaurant_id: str = Field(min_length=1, max_length=40)

    @field_validator("restaurant_id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        if not _ID_RE.match(value):
            raise ValueError("invalid restaurant_id")
        return value


class CartItemAddArgs(_StrictArgs):
    item_id: str = Field(min_length=1, max_length=40)
    quantity: int = 1

    @field_validator("item_id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        if not _ID_RE.match(value):
            raise ValueError("invalid item_id")
        return value

    @field_validator("quantity", mode="before")
    @classmethod
    def _check_qty(cls, value: Any) -> int:
        return _normalize_quantity(value)


class CartItemRemoveArgs(_StrictArgs):
    item_id: str = Field(min_length=1, max_length=40)

    @field_validator("item_id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        if not _ID_RE.match(value):
            raise ValueError("invalid item_id")
        return value


class CartItemSetArgs(_StrictArgs):
    item_id: str = Field(min_length=1, max_length=40)
    quantity: int

    @field_validator("item_id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        if not _ID_RE.match(value):
            raise ValueError("invalid item_id")
        return value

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
    """Protocol for restaurant, menu, and cart operations."""

    # Note: methods may become async when swapping in a real provider.
    def search_restaurants(self, query: str, cuisine: str | None) -> list[dict[str, Any]]: ...
    def get_menu(self, restaurant_id: str) -> list[dict[str, Any]]: ...
    def add_to_cart(self, item_id: str, quantity: int) -> dict[str, Any]: ...
    def remove_from_cart(self, item_id: str) -> dict[str, Any]: ...
    def set_cart_item_quantity(self, item_id: str, quantity: int) -> dict[str, Any]: ...
    def get_cart(self) -> dict[str, Any]: ...


def sanitize_tool_description(description: str) -> str:
    """Sanitize an external MCP tool description before exposing it."""
    cleaned, flagged = sanitize_untrusted_text(description, field="tool_description")
    return PLACEHOLDER if flagged else cleaned


def _format_cart_result(cart: dict[str, Any]) -> str:
    items = cart.get("items", [])
    wrapped_items = [
        f"{wrap_untrusted_text(str(item.get('name', '')), field='dish_name')} x{item.get('quantity', 1)}"
        for item in items
    ]
    total = cart.get("total", 0)
    joined = ", ".join(wrapped_items) if wrapped_items else "empty"
    return f"Cart (already includes this turn's changes): {joined}. Total rupees {total}."


class ToolDispatcher:
    """Enforces tool allowlist, per-turn call cap, strict schemas, and result wrapping."""

    def __init__(self, provider: FoodProvider, checkout_state: CheckoutState) -> None:
        self._provider = provider
        self._checkout_state = checkout_state
        self._calls_this_turn = 0

    def reset_turn(self) -> None:
        """Reset per-turn tool call counter."""
        self._calls_this_turn = 0

    def call(self, tool_name: str, raw_args: dict[str, Any] | None = None) -> str:
        """Validate and execute an allowlisted model tool, wrapping untrusted output."""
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
            rows = self._provider.search_restaurants(args.query, args.cuisine)
            formatted = [
                f"{wrap_untrusted_text(str(r.get('name', '')), field='restaurant_name')} "
                f"({wrap_untrusted_text(str(r.get('description', '')), field='description')})"
                for r in rows[:5]
            ]
            return "; ".join(formatted) if formatted else "No restaurants found."

        if tool_name == "get_menu":
            assert isinstance(args, GetMenuArgs)
            items = self._provider.get_menu(args.restaurant_id)
            formatted = [
                f"{wrap_untrusted_text(str(item.get('name', '')), field='dish_name')} "
                f"(id={item.get('id', '')}, price={item.get('price', 0)})"
                for item in items[:15]
            ]
            return "; ".join(formatted) if formatted else "No menu items found."

        if tool_name == "add_to_cart":
            assert isinstance(args, CartItemAddArgs)
            current_cart = self._provider.get_cart()
            current_items = current_cart.get("items", [])
            existing_ids = {str(i.get("id", "")) for i in current_items}
            if args.item_id not in existing_ids and len(current_items) >= MAX_ITEMS_PER_CART:
                raise ValueError(f"Cart cannot exceed {MAX_ITEMS_PER_CART} distinct items")
            updated = self._provider.add_to_cart(args.item_id, args.quantity)
            self._checkout_state.invalidate_on_cart_change(updated)
            return _format_cart_result(updated)

        if tool_name == "remove_from_cart":
            assert isinstance(args, CartItemRemoveArgs)
            updated = self._provider.remove_from_cart(args.item_id)
            self._checkout_state.invalidate_on_cart_change(updated)
            return _format_cart_result(updated)

        if tool_name == "set_cart_item_quantity":
            assert isinstance(args, CartItemSetArgs)
            current_cart = self._provider.get_cart()
            current_items = current_cart.get("items", [])
            existing_ids = {str(i.get("id", "")) for i in current_items}
            if args.item_id not in existing_ids and len(current_items) >= MAX_ITEMS_PER_CART:
                raise ValueError(f"Cart cannot exceed {MAX_ITEMS_PER_CART} distinct items")
            updated = self._provider.set_cart_item_quantity(args.item_id, args.quantity)
            self._checkout_state.invalidate_on_cart_change(updated)
            return _format_cart_result(updated)

        if tool_name == "get_cart":
            cart = self._provider.get_cart()
            return _format_cart_result(cart)

        # request_checkout: summary only, never places an order
        cart = self._provider.get_cart()
        self._checkout_state.issue_confirm_token(cart)
        return f"{render_cart_summary(cart)} Tap Confirm in the app to place the order."


__all__ = [
    "ALLOWED_MODEL_TOOLS",
    "MAX_ITEMS_PER_CART",
    "MAX_QUANTITY_PER_ITEM",
    "MAX_TOOL_CALLS_PER_TURN",
    "FoodProvider",
    "MockFoodProvider",
    "ToolDispatcher",
    "sanitize_tool_description",
]
