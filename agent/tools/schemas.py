"""Strict Pydantic argument schemas and allowlist constants for model tools."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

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
