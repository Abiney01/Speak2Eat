"""FoodProvider protocol and provider factory."""

from __future__ import annotations

from typing import Any, Literal, Protocol, TypedDict

from env import OrderingMode
from tools.mock_provider import Cart, MockFoodProvider, OrderResult

DishDiet = Literal["veg", "non_veg", "egg", "vegan"]
DishSpice = Literal["none", "mild", "medium", "hot", "extra_hot"]
DishCategory = Literal["food", "drink"]

_ALLOWED_DISH_DIETS = frozenset({"veg", "non_veg", "egg", "vegan"})
_ALLOWED_DISH_CATEGORIES = frozenset({"food", "drink"})

# Single canonical spice order: none < mild < medium < hot = spicy < extra_hot = extra_spicy
SPICE_ORDER: dict[str, int] = {
    "none": 0,
    "mild": 1,
    "medium": 2,
    "hot": 3,
    "spicy": 3,
    "extra_hot": 4,
    "extra_spicy": 4,
}
_CANONICAL_DISH_SPICE: dict[str, DishSpice] = {
    "none": "none",
    "mild": "mild",
    "medium": "medium",
    "hot": "hot",
    "spicy": "hot",
    "extra_hot": "extra_hot",
    "extra_spicy": "extra_hot",
}

ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanuts",
    "tree_nut": "tree_nuts",
    "egg": "eggs",
}


def normalize_allergen(raw: str) -> str:
    """Normalize a single allergen token (e.g., singular fixture names -> canonical plural)."""
    cleaned = raw.strip().lower().replace("-", "_").replace(" ", "_")
    return ALLERGEN_ALIASES.get(cleaned, cleaned)


def spice_rank(value: str | None) -> int | None:
    """Return canonical numeric spice rank (0..4), or None if unknown/unrecognized."""
    if not isinstance(value, str):
        return None
    norm = value.strip().lower().replace("-", "_").replace(" ", "_")
    return SPICE_ORDER.get(norm)


class DishDict(TypedDict, total=False):
    """Canonical FoodProvider dish shape with optional structured tag fields."""

    id: str
    restaurant_id: str
    name: str
    category: DishCategory
    price_paise: int
    veg: bool
    available: bool
    description: str
    diet: DishDiet | None
    vegan: bool | None
    jain: bool | None
    cuisine: str | None
    spice: DishSpice | None
    allergens: list[str] | None
    is_featured: bool
    inferred: bool


def normalize_dish_tags(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize provider dish tags in one adapter function.

    - Preserves explicit structured tags (`diet`, `vegan`, `jain`, `category`, `cuisine`,
      `spice`, `allergens`, `is_featured`, `available`) with `inferred=False` when present.
    - When `diet` is missing but boolean `veg` is provided, infers `diet` and marks `inferred=True`.
    - Distinguishes unknown vs empty:
      - `allergens=None` or missing stays `None` (unknown / unsafe when user has allergies).
      - `allergens=[]` stays `[]` (verified none).
      - Missing `vegan` or `jain` stays `None` (never defaults to False/True).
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

    raw_vegan = raw.get("vegan")
    if isinstance(raw_vegan, bool):
        out["vegan"] = raw_vegan
    elif out.get("diet") == "vegan":
        out["vegan"] = True
    else:
        out["vegan"] = None

    raw_jain = raw.get("jain")
    out["jain"] = raw_jain if isinstance(raw_jain, bool) else None

    raw_category = raw.get("category")
    if isinstance(raw_category, str) and raw_category.strip().lower() in _ALLOWED_DISH_CATEGORIES:
        out["category"] = raw_category.strip().lower()
    else:
        out["category"] = "food"

    raw_cuisine = raw.get("cuisine")
    if isinstance(raw_cuisine, str) and raw_cuisine.strip():
        out["cuisine"] = raw_cuisine.strip().lower()
    else:
        out["cuisine"] = None

    raw_spice = raw.get("spice")
    if isinstance(raw_spice, str):
        norm_spice = raw_spice.strip().lower().replace("-", "_").replace(" ", "_")
        out["spice"] = _CANONICAL_DISH_SPICE.get(norm_spice)
    else:
        out["spice"] = None

    raw_allergens = raw.get("allergens")
    if isinstance(raw_allergens, (list, tuple)):
        out["allergens"] = [
            normalize_allergen(a)
            for a in raw_allergens
            if isinstance(a, str) and a.strip()
        ]
    else:
        # Unknown allergen data stays None (never defaults to [], which implies verified safe)
        out["allergens"] = None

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
