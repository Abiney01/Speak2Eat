"""FoodProvider protocol and provider factory."""

from __future__ import annotations

from typing import Any, Protocol

from tools.mock_provider import Cart, MockFoodProvider, OrderResult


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
