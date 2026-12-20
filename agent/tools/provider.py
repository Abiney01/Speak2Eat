"""FoodProvider protocol and provider factory."""

from __future__ import annotations

from typing import Any, Literal, Protocol, TypedDict

from env import OrderingMode
from tools.mock_provider import Cart, MockFoodProvider, OrderResult

DishDiet = Literal["veg", "non_veg", "egg", "vegan"]
DishSpice = Literal["mild", "medium", "hot"]

_ALLOWED_DISH_DIETS = frozenset({"veg", "non_veg", "egg", "vegan"})
_ALLOWED_DISH_SPICES = frozenset({"mild", "medium", "hot"})


class DishDict(TypedDict, total=False):
    """Canonical FoodProvider dish shape with optional structured tag fields."""

    id: str
    restaurant_id: str
    name: str
    price_paise: int
    veg: bool
    available: bool
    description: str
    diet: DishDiet | None
    cuisine: str | None
    spice: DishSpice | None
    allergens: list[str]
    is_featured: bool
    inferred: bool


def normalize_dish_tags(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize provider dish tags in one adapter function.

    - Preserves explicit structured tags (`diet`, `cuisine`, `spice`, `allergens`, `is_featured`)
      with `inferred=False` when present.
    - When `diet` is missing but boolean `veg` is provided, infers `diet` and marks `inferred=True`.
    - Missing `allergens` stays omitted/`None` (never defaults to `[]`, which would falsely imply safe).
    """
    out = dict(raw)
    inferred = bool(raw.get("inferred", False))

    raw_diet = raw.get("diet")
    if isinstance(raw_diet, str) and raw_diet.strip().lower() in _ALLOWED_DISH_DIETS:
        out["diet"] = raw_diet.strip().lower()
    elif raw_diet is None and isinstance(raw.get("veg"), bool):
        out["diet"] = "veg" if raw["veg"] else "non_veg"
        inferred = True
    else:
        out["diet"] = None

    raw_cuisine = raw.get("cuisine")
    if isinstance(raw_cuisine, str) and raw_cuisine.strip():
        out["cuisine"] = raw_cuisine.strip().lower()
    else:
        out["cuisine"] = None

    raw_spice = raw.get("spice")
    if isinstance(raw_spice, str) and raw_spice.strip().lower() in _ALLOWED_DISH_SPICES:
        out["spice"] = raw_spice.strip().lower()
    else:
        out["spice"] = None

    raw_allergens = raw.get("allergens")
    if isinstance(raw_allergens, list):
        out["allergens"] = [
            str(a).strip().lower()
            for a in raw_allergens
            if isinstance(a, str) and a.strip()
        ]
    else:
        # Missing allergen data is "unknown", never an empty safe list
        out.pop("allergens", None)

    out["is_featured"] = bool(raw.get("is_featured", False))
    out["inferred"] = inferred
    return out


class OrderingDisabledError(RuntimeError):
    """Raised when a search, menu, cart, or order operation is attempted while disabled."""


class FoodProvider(Protocol):
    """Async protocol for restaurant, menu, cart, and order operations."""

    label: str

    async def search_restaurants(self, query: str, cuisine: str | None) -> list[dict[str, Any]]: ...
    async def get_menu(self, restaurant_id: str) -> list[dict[str, Any]]: ...
    async def add_to_cart(self, item_id: str, quantity: int) -> Cart: ...
    async def remove_from_cart(self, item_id: str) -> Cart: ...
    async def set_cart_item_quantity(self, item_id: str, quantity: int) -> Cart: ...
    async def get_cart(self) -> Cart: ...
    async def place_order(self, cart: Cart, idempotency_key: str) -> OrderResult: ...


class DisabledFoodProvider:
    """Fail-closed provider for production when ORDERING_MODE=disabled.

    Production disabled has no catalogue so mock restaurants are never shown to real users.
    """

    label: str = "disabled"
    provider_name: str = "disabled"

    async def search_restaurants(self, query: str, cuisine: str | None) -> list[dict[str, Any]]:
        raise OrderingDisabledError("Ordering isn't available right now.")

    async def get_menu(self, restaurant_id: str) -> list[dict[str, Any]]:
        raise OrderingDisabledError("Ordering isn't available right now.")

    async def add_to_cart(self, item_id: str, quantity: int) -> Cart:
        raise OrderingDisabledError("Ordering isn't available right now.")

    async def remove_from_cart(self, item_id: str) -> Cart:
        raise OrderingDisabledError("Ordering isn't available right now.")

    async def set_cart_item_quantity(self, item_id: str, quantity: int) -> Cart:
        raise OrderingDisabledError("Ordering isn't available right now.")

    async def get_cart(self) -> Cart:
        return Cart(
            provider=self.provider_name,
            restaurant_id="",
            restaurant_name="",
            items=[],
            subtotal_paise=0,
            fees_paise=0,
            total_paise=0,
        )

    async def place_order(self, cart: Cart, idempotency_key: str) -> OrderResult:
        raise OrderingDisabledError("Ordering isn't available right now.")


def get_provider(
    provider_enum: str,
    mode: OrderingMode,
    user_connection: Any = None,
    *,
    is_dev: bool,
) -> FoodProvider:
    """Return a FoodProvider for the given provider, ordering mode, and environment."""
    if mode not in {"disabled", "simulated", "live"}:
        raise ValueError(f"Unsupported ordering mode: {mode!r}")

    if not is_dev:
        if mode == "disabled":
            return DisabledFoodProvider()
        if mode == "simulated":
            raise ValueError("MockFoodProvider is forbidden in production.")
        raise NotImplementedError("Live SwiggyProvider is not implemented yet.")

    if mode == "live":
        raise ValueError("Live SwiggyProvider is forbidden in development.")
    # Dev disabled keeps MockFoodProvider so the voice flow can reach Confirm.
    normalized = provider_enum.upper() if provider_enum else "SWIGGY"
    provider_name = normalized if normalized in {"SWIGGY", "ZOMATO"} else "SWIGGY"
    return MockFoodProvider(provider_name=provider_name)
