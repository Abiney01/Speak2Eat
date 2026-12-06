"""Allowlisted, schema-validated model tools and mock Swiggy stubs (no real Swiggy)."""

from __future__ import annotations

from tools.dispatcher import ToolDispatcher, sanitize_tool_description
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
from tools.provider import (
    DisabledFoodProvider,
    FoodProvider,
    OrderingDisabledError,
    get_provider,
)
from tools.schemas import (
    ALLOWED_MODEL_TOOLS,
    MAX_ITEMS_PER_CART,
    MAX_QUANTITY_PER_ITEM,
    MAX_TOOL_CALLS_PER_TURN,
)

__all__ = [
    "ALLOWED_MODEL_TOOLS",
    "MAX_ITEMS_PER_CART",
    "MAX_QUANTITY_PER_ITEM",
    "MAX_TOOL_CALLS_PER_TURN",
    "VALID_MOCK_SCENARIOS",
    "Cart",
    "CartItem",
    "DisabledFoodProvider",
    "FoodProvider",
    "ItemUnavailableError",
    "MockFoodProvider",
    "MockScenario",
    "OrderResult",
    "OrderingDisabledError",
    "PlaceOrderRejectedError",
    "PlaceOrderTimeoutError",
    "PriceChangedError",
    "ProviderError",
    "ToolDispatcher",
    "get_provider",
    "sanitize_tool_description",
]
