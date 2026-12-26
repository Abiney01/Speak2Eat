"""In-memory MockFoodProvider satisfying the FoodProvider protocol (no real Swiggy calls)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, TypedDict

from settings import get_agent_settings

DEFAULT_FIXTURE_PATH = (
    Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "mock_menu.json"
)
_ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanuts",
    "tree_nut": "tree_nuts",
    "egg": "eggs",
}

MAX_QUANTITY_PER_ITEM = 10
MAX_ITEMS_PER_CART = 15
DELIVERY_FEE_PAISE = 3000

MockScenario = Literal[
    "ok",
    "item_unavailable",
    "price_changed_before_place",
    "place_timeout",
    "place_rejected",
]
VALID_MOCK_SCENARIOS: frozenset[str] = frozenset(
    {
        "ok",
        "item_unavailable",
        "price_changed_before_place",
        "place_timeout",
        "place_rejected",
    }
)


class ProviderError(Exception):
    """Base error for food provider order placement failures."""


class ItemUnavailableError(ProviderError):
    """Raised when a cart item becomes unavailable before placement."""


class PriceChangedError(ProviderError):
    """Raised when cart prices change before placement."""


class PlaceOrderTimeoutError(ProviderError, TimeoutError):
    """Raised when order placement times out."""


class PlaceOrderRejectedError(ProviderError):
    """Raised when the provider rejects order placement."""


class CartItem(TypedDict):
    """Single item in a Cart, with price in integer paise."""

    id: str
    name: str
    quantity: int
    price_paise: int


class Cart(TypedDict):
    """Canonical cart representation with all monetary fields in integer paise."""

    provider: str
    restaurant_id: str
    restaurant_name: str
    items: list[CartItem]
    subtotal_paise: int
    fees_paise: int
    total_paise: int


@dataclass(frozen=True)
class OrderResult:
    """Result returned by FoodProvider.place_order."""

    provider_order_ref: str
    status: str
    total_paise: int
    placed_at: str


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


_GENERIC_SEARCH_WORDS: frozenset[str] = frozenset(
    {"food", "restaurant", "restaurants", "order", "want", "some"}
)


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


@dataclass(frozen=True)
class _Restaurant:
    id: str
    name: str
    cuisine: str
    description: str
    tags: tuple[str, ...] = ()
    pure_veg: bool | None = None


@dataclass(frozen=True)
class _Dish:
    id: str
    restaurant_id: str
    name: str
    price_paise: int  # integer paise
    veg: bool
    diet: Literal["veg", "non_veg", "egg", "vegan"] = "veg"
    cuisine: str = "indian"
    spice: Literal["none", "mild", "medium", "hot", "extra_hot"] = "mild"
    allergens: tuple[str, ...] | None = None  # None = unknown, () = verified none
    is_featured: bool = False
    category: Literal["food", "drink"] = "food"
    course: Literal["main", "bread", "rice", "side", "drink", "dessert"] | None = None
    vegan: bool | None = None  # None = unknown
    jain: bool | None = None  # None = unknown
    available: bool = True


_RESTAURANTS: tuple[_Restaurant, ...] = (
    _Restaurant(
        id="rest-sagar",
        name="Sagar Ratna",
        cuisine="South Indian",
        description="Dosas, idlis, and filter coffee",
        tags=("breakfast", "south indian", "tiffin"),
        pure_veg=True,
    ),
    _Restaurant(
        id="rest-punjab",
        name="Punjab Grill",
        cuisine="North Indian",
        description="Tandoor classics, curries, and biryanis",
        tags=("north indian", "tandoor", "lunch", "dinner"),
        pure_veg=False,
    ),
    _Restaurant(
        id="rest-darshini",
        name="MTR Darshini",
        cuisine="South Indian",
        description="Classic South Indian breakfast: idli, dosa, poha, and upma",
        tags=("breakfast", "south indian", "tiffin"),
        pure_veg=True,
    ),
)

_DISHES: tuple[_Dish, ...] = (
    # Sagar Ratna (6 dishes)
    _Dish(
        id="dosa-masala",
        restaurant_id="rest-sagar",
        name="Masala Dosa",
        price_paise=14000,
        veg=True,
        diet="veg",
        cuisine="south_indian",
        spice="medium",
        allergens=("dairy",),
        is_featured=True,
        category="food",
        course="main",
        vegan=False,
        jain=False,
        available=True,
    ),
    _Dish(
        id="idli-sambar",
        restaurant_id="rest-sagar",
        name="Idli Sambar",
        price_paise=9000,
        veg=True,
        diet="vegan",
        cuisine="south_indian",
        spice="mild",
        allergens=(),
        is_featured=True,
        category="food",
        course="main",
        vegan=True,
        jain=None,  # sambar may contain onion/shallots
        available=True,
    ),
    _Dish(
        id="vada-medu",
        restaurant_id="rest-sagar",
        name="Medu Vada",
        price_paise=9500,
        veg=True,
        diet="vegan",
        cuisine="south_indian",
        spice="mild",
        allergens=(),
        is_featured=False,
        category="food",
        course="side",
        vegan=True,
        jain=None,  # batter may contain onion/ginger
        available=True,
    ),
    _Dish(
        id="uttapam-onion",
        restaurant_id="rest-sagar",
        name="Onion Uttapam",
        price_paise=13000,
        veg=True,
        diet="veg",
        cuisine="south_indian",
        spice="mild",
        allergens=("dairy",),
        is_featured=False,
        category="food",
        course="main",
        vegan=False,
        jain=False,
        available=True,
    ),
    _Dish(
        id="pongal-ven",
        restaurant_id="rest-sagar",
        name="Ven Pongal",
        price_paise=11500,
        veg=True,
        diet="veg",
        cuisine="south_indian",
        spice="mild",
        allergens=("dairy", "tree_nuts"),
        is_featured=False,
        category="food",
        course="rice",
        vegan=False,
        jain=None,  # often tempered with ginger
        available=True,
    ),
    _Dish(
        id="coffee-filter",
        restaurant_id="rest-sagar",
        name="Filter Coffee",
        price_paise=6000,
        veg=True,
        diet="veg",
        cuisine="south_indian",
        spice="none",
        allergens=("dairy",),
        is_featured=False,
        category="drink",
        course="drink",
        vegan=False,
        jain=True,
        available=True,
    ),
    # Punjab Grill (6 dishes)
    _Dish(
        id="paneer-tikka",
        restaurant_id="rest-punjab",
        name="Paneer Tikka",
        price_paise=26000,
        veg=True,
        diet="veg",
        cuisine="north_indian",
        spice="medium",
        allergens=("dairy",),
        is_featured=True,
        category="food",
        course="main",
        vegan=False,
        jain=None,  # marinade may contain garlic/onion/ginger
        available=True,
    ),
    _Dish(
        id="butter-chicken",
        restaurant_id="rest-punjab",
        name="Butter Chicken",
        price_paise=32000,
        veg=False,
        diet="non_veg",
        cuisine="north_indian",
        spice="medium",
        allergens=("dairy", "tree_nuts"),
        is_featured=True,
        category="food",
        course="main",
        vegan=False,
        jain=False,
        available=True,
    ),
    _Dish(
        id="dal-makhani",
        restaurant_id="rest-punjab",
        name="Dal Makhani",
        price_paise=24000,
        veg=True,
        diet="veg",
        cuisine="north_indian",
        spice="mild",
        allergens=("dairy",),
        is_featured=False,
        category="food",
        course="main",
        vegan=False,
        jain=None,  # often contains onion/garlic
        available=True,
    ),
    _Dish(
        id="naan-garlic",
        restaurant_id="rest-punjab",
        name="Garlic Naan",
        price_paise=7500,
        veg=True,
        diet="veg",
        cuisine="north_indian",
        spice="mild",
        allergens=("gluten", "dairy"),
        is_featured=False,
        category="food",
        course="bread",
        vegan=False,
        jain=False,
        available=True,
    ),
    _Dish(
        id="biryani-chicken",
        restaurant_id="rest-punjab",
        name="Chicken Dum Biryani",
        price_paise=29000,
        veg=False,
        diet="non_veg",
        cuisine="north_indian",
        spice="hot",
        allergens=("dairy",),
        is_featured=True,
        category="food",
        course="rice",
        vegan=False,
        jain=False,
        available=True,
    ),
    _Dish(
        id="lassi-mango",
        restaurant_id="rest-punjab",
        name="Mango Lassi",
        price_paise=11000,
        veg=True,
        diet="veg",
        cuisine="north_indian",
        spice="none",
        allergens=("dairy",),
        is_featured=False,
        category="drink",
        course="drink",
        vegan=False,
        jain=True,
        available=True,
    ),
    # MTR Darshini (4 dishes)
    _Dish(
        id="darshini-idli",
        restaurant_id="rest-darshini",
        name="Idli",
        price_paise=8000,
        veg=True,
        diet="vegan",
        cuisine="south_indian",
        spice="mild",
        allergens=(),
        is_featured=True,
        category="food",
        course="main",
        vegan=True,
        jain=True,
        available=True,
    ),
    _Dish(
        id="darshini-dosa",
        restaurant_id="rest-darshini",
        name="Dosa",
        price_paise=11000,
        veg=True,
        diet="veg",
        cuisine="south_indian",
        spice="mild",
        allergens=("dairy",),
        is_featured=False,
        category="food",
        course="main",
        vegan=False,
        jain=None,  # unsure of accompaniments
        available=True,
    ),
    _Dish(
        id="darshini-poha",
        restaurant_id="rest-darshini",
        name="Poha",
        price_paise=7500,
        veg=True,
        diet="vegan",
        cuisine="maharashtrian",
        spice="mild",
        allergens=("peanuts",),
        is_featured=False,
        category="food",
        course="side",
        vegan=True,
        jain=None,  # often contains onion/potato
        available=True,
    ),
    _Dish(
        id="darshini-upma",
        restaurant_id="rest-darshini",
        name="Upma",
        price_paise=8500,
        veg=True,
        diet="veg",
        cuisine="south_indian",
        spice="mild",
        allergens=("gluten", "tree_nuts", "mustard"),
        is_featured=False,
        category="food",
        course="side",
        vegan=None,  # unsure whether ghee is used
        jain=None,  # may contain onion/ginger
        available=True,
    ),
)

_DISHES_BY_ID: dict[str, _Dish] = {dish.id: dish for dish in _DISHES}


def _normalize_fixture_allergens(raw: Any) -> tuple[str, ...] | None:
    if raw is None:
        return None
    if not isinstance(raw, list):
        return None
    return tuple(
        _ALLERGEN_ALIASES.get(token, token)
        for a in raw
        if isinstance(a, str) and (token := a.strip().lower().replace("-", "_").replace(" ", "_"))
    )


def load_fixture_menu(
    path: Path | None = None,
) -> tuple[tuple[_Restaurant, ...], tuple[_Dish, ...]]:
    """Load and normalize restaurants and dishes from tests/fixtures/mock_menu.json."""
    fixture_path = path or DEFAULT_FIXTURE_PATH
    data = json.loads(fixture_path.read_text(encoding="utf-8"))
    restaurants: list[_Restaurant] = []
    dishes: list[_Dish] = []
    for raw_r in data.get("restaurants", []):
        rid = str(raw_r["id"])
        raw_cuisines = raw_r.get("cuisines") or []
        cuisine_display = ", ".join(str(c) for c in raw_cuisines)
        primary_cuisine = str(raw_cuisines[0]).strip().lower().replace(" ", "_") if raw_cuisines else "indian"
        tags = tuple(str(c).strip().lower() for c in raw_cuisines if str(c).strip())
        restaurants.append(
            _Restaurant(
                id=rid,
                name=str(raw_r["name"]),
                cuisine=cuisine_display,
                description=f"{cuisine_display} dishes and drinks",
                tags=tags,
                pure_veg=raw_r.get("pure_veg") if isinstance(raw_r.get("pure_veg"), bool) else None,
            )
        )
        for raw_i in raw_r.get("items", []):
            raw_diet = str(raw_i.get("diet") or "veg").strip().lower()
            diet_val: Literal["veg", "non_veg", "egg", "vegan"]
            if raw_diet in {"veg", "non_veg", "egg", "vegan"}:
                diet_val = raw_diet  # type: ignore[assignment]
            else:
                diet_val = "veg"
            is_veg = diet_val in {"veg", "vegan"}
            raw_spice = str(raw_i.get("spice") or "mild").strip().lower()
            spice_val: Literal["none", "mild", "medium", "hot", "extra_hot"]
            if raw_spice in {"none", "mild", "medium", "hot", "extra_hot"}:
                spice_val = raw_spice  # type: ignore[assignment]
            else:
                spice_val = "mild"
            raw_cat = str(raw_i.get("category") or "food").strip().lower()
            cat_val: Literal["food", "drink"] = "drink" if raw_cat == "drink" else "food"
            raw_course = str(raw_i.get("course") or "").strip().lower()
            course_val: Literal["main", "bread", "rice", "side", "drink", "dessert"] | None
            if raw_course in {"main", "bread", "rice", "side", "drink", "dessert"}:
                course_val = raw_course  # type: ignore[assignment]
            else:
                course_val = None
            raw_vegan = raw_i.get("vegan")
            raw_jain = raw_i.get("jain")
            dishes.append(
                _Dish(
                    id=str(raw_i["id"]),
                    restaurant_id=rid,
                    name=str(raw_i["name"]),
                    price_paise=int(raw_i["price_paise"]),
                    veg=is_veg,
                    diet=diet_val,
                    cuisine=primary_cuisine,
                    spice=spice_val,
                    allergens=_normalize_fixture_allergens(raw_i.get("allergens")),
                    is_featured=False,
                    category=cat_val,
                    course=course_val,
                    vegan=raw_vegan if isinstance(raw_vegan, bool) else None,
                    jain=raw_jain if isinstance(raw_jain, bool) else None,
                    available=bool(raw_i.get("available", True)),
                )
            )
    return tuple(restaurants), tuple(dishes)


class MockFoodProvider:
    """In-memory mock food provider supporting app defaults and fixture-only test mode."""

    label: str = "mock"
    provider_name: str = "mock"

    def __init__(
        self,
        provider_name: str = "mock",
        *,
        scenario: str | None = None,
        include_fixtures: bool = True,
        fixtures_only: bool = False,
        fixture_path: Path | None = None,
    ) -> None:
        self.provider_name = provider_name
        if fixtures_only:
            self._restaurants, self._dishes = load_fixture_menu(fixture_path)
        elif include_fixtures and (fixture_path or DEFAULT_FIXTURE_PATH).exists():
            fx_rests, fx_dishes = load_fixture_menu(fixture_path)
            self._restaurants = (*_RESTAURANTS, *fx_rests)
            self._dishes = (*_DISHES, *fx_dishes)
        else:
            self._restaurants = _RESTAURANTS
            self._dishes = _DISHES
        self._dishes_by_id: dict[str, _Dish] = {d.id: d for d in self._dishes}
        self._cart_quantities: dict[str, int] = {}
        self._orders_by_key: dict[str, OrderResult] = {}
        self._order_seq: int = 0
        self._price_overrides: dict[str, int] = {}
        self._price_bump_applied: bool = False
        raw_scenario = scenario if scenario is not None else (get_agent_settings().mock_scenario or "ok")
        self.set_scenario(raw_scenario)

    @property
    def scenario(self) -> MockScenario:
        """Return the active failure-injection scenario for this provider instance."""
        return self._scenario

    def set_scenario(self, scenario: str) -> MockScenario:
        """Set the failure-injection scenario on this instance only."""
        normalized = scenario.strip().lower()
        if normalized not in VALID_MOCK_SCENARIOS:
            raise ValueError(
                f"Invalid MOCK_SCENARIO={scenario!r}; expected one of {sorted(VALID_MOCK_SCENARIOS)}"
            )
        self._scenario: MockScenario = normalized  # type: ignore[assignment]
        self._price_bump_applied = False
        return self._scenario

    async def search_restaurants(self, query: str, cuisine: str | None = None) -> list[dict[str, Any]]:
        """Search fixed restaurants using ranked token overlap over name, cuisine, tags, and dishes."""
        q = query.strip()
        q_tokens = _tokenize(q) - _GENERIC_SEARCH_WORDS
        c_tokens = _tokenize(cuisine) if cuisine and cuisine.strip() else set()
        scored: list[tuple[int, dict[str, Any]]] = []

        for restaurant in self._restaurants:
            rest_cuisine_tokens = _tokenize(restaurant.cuisine)
            if c_tokens and not c_tokens.issubset(rest_cuisine_tokens):
                continue

            row = {
                "id": restaurant.id,
                "name": restaurant.name,
                "cuisine": restaurant.cuisine,
                "description": restaurant.description,
                "tags": list(restaurant.tags),
                "pure_veg": restaurant.pure_veg,
            }
            if not q or q in ("*", "all") or not q_tokens:
                scored.append((1, row))
                continue

            dish_names = [d.name for d in self._dishes if d.restaurant_id == restaurant.id]
            haystack_tokens = (
                _tokenize(restaurant.name)
                | rest_cuisine_tokens
                | _tokenize(" ".join(restaurant.tags))
                | _tokenize(" ".join(dish_names))
            )
            overlap = len(q_tokens & haystack_tokens)
            if overlap > 0:
                scored.append((overlap, row))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [row for _, row in scored]

    async def get_menu(self, restaurant_id: str) -> list[dict[str, Any]]:
        """Return menu items for the given restaurant_id."""
        return [
            {
                "id": dish.id,
                "restaurant_id": dish.restaurant_id,
                "name": dish.name,
                "category": dish.category,
                "course": dish.course,
                "price_paise": dish.price_paise,
                "veg": dish.veg,
                "diet": dish.diet,
                "vegan": dish.vegan,
                "jain": dish.jain,
                "cuisine": dish.cuisine,
                "spice": dish.spice,
                "allergens": list(dish.allergens) if dish.allergens is not None else None,
                "available": dish.available,
                "is_featured": dish.is_featured,
                "inferred": False,
            }
            for dish in self._dishes
            if dish.restaurant_id == restaurant_id
        ]

    async def add_to_cart(self, item_id: str, quantity: int | None = 1) -> Cart:
        """Add quantity of item_id to the cart (null becomes 1; negatives rejected)."""
        dish = self._dishes_by_id.get(item_id)
        if dish is None:
            raise ValueError(f"Unknown item_id: {item_id}")

        if self._cart_quantities:
            first_id = next(iter(self._cart_quantities))
            cart_rest_id = self._dishes_by_id[first_id].restaurant_id
            if dish.restaurant_id != cart_rest_id:
                raise ValueError(
                    "Cannot mix items from different restaurants in the same cart. Clear the cart first."
                )

        qty = _normalize_quantity(quantity)
        existing = self._cart_quantities.get(item_id, 0)
        if existing == 0 and len(self._cart_quantities) >= MAX_ITEMS_PER_CART:
            raise ValueError(f"Cart cannot exceed {MAX_ITEMS_PER_CART} distinct items")

        new_qty = existing + qty
        if new_qty > MAX_QUANTITY_PER_ITEM:
            raise ValueError(f"quantity cannot exceed {MAX_QUANTITY_PER_ITEM}")

        self._cart_quantities[item_id] = new_qty
        return await self.get_cart()

    async def remove_from_cart(self, item_id: str) -> Cart:
        """Remove item_id from the cart completely."""
        self._cart_quantities.pop(item_id, None)
        return await self.get_cart()

    async def set_cart_item_quantity(self, item_id: str, quantity: int | None) -> Cart:
        """Set explicit quantity for item_id in the cart (null becomes 1; negatives rejected)."""
        dish = self._dishes_by_id.get(item_id)
        if dish is None:
            raise ValueError(f"Unknown item_id: {item_id}")

        qty = _normalize_quantity(quantity)
        if item_id not in self._cart_quantities and len(self._cart_quantities) >= MAX_ITEMS_PER_CART:
            raise ValueError(f"Cart cannot exceed {MAX_ITEMS_PER_CART} distinct items")

        self._cart_quantities[item_id] = qty
        return await self.get_cart()

    async def get_cart(self) -> Cart:
        """Return a fresh snapshot of the current cart with integer paise totals."""
        items: list[CartItem] = []
        subtotal_paise = 0
        for item_id, qty in self._cart_quantities.items():
            dish = self._dishes_by_id[item_id]
            unit_price = self._price_overrides.get(item_id, dish.price_paise)
            subtotal_paise += unit_price * qty
            items.append(
                {
                    "id": dish.id,
                    "name": dish.name,
                    "quantity": qty,
                    "price_paise": unit_price,
                }
            )

        fees_paise = DELIVERY_FEE_PAISE if items else 0
        restaurant_id = ""
        restaurant_name = ""
        if self._cart_quantities:
            first_id = next(iter(self._cart_quantities))
            restaurant_id = self._dishes_by_id[first_id].restaurant_id
            restaurant_name = next(
                (r.name for r in self._restaurants if r.id == restaurant_id),
                "",
            )
        return {
            "provider": self.provider_name,
            "restaurant_id": restaurant_id,
            "restaurant_name": restaurant_name,
            "items": items,
            "subtotal_paise": subtotal_paise,
            "fees_paise": fees_paise,
            "total_paise": subtotal_paise + fees_paise,
        }

    async def place_order(self, cart: Cart, idempotency_key: str) -> OrderResult:
        """Place a simulated order with idempotency and MOCK_SCENARIO failure injection."""
        if not idempotency_key or not idempotency_key.strip():
            raise ValueError("idempotency_key must be non-empty")

        existing = self._orders_by_key.get(idempotency_key)
        if existing is not None:
            return existing

        if not cart.get("items"):
            raise ValueError("Cannot place an order with an empty cart")

        if self._scenario == "item_unavailable":
            raise ItemUnavailableError("One or more items in your cart are no longer available.")

        if self._scenario == "price_changed_before_place" and not self._price_bump_applied:
            first_id = str(cart["items"][0]["id"])
            base_price = self._price_overrides.get(
                first_id,
                self._dishes_by_id[first_id].price_paise if first_id in self._dishes_by_id else int(cart["items"][0]["price_paise"]),
            )
            self._price_overrides[first_id] = base_price + 1000
            self._price_bump_applied = True
            raise PriceChangedError("Item prices changed before order placement.")

        if self._scenario == "place_timeout":
            raise PlaceOrderTimeoutError("Order placement timed out.")

        if self._scenario == "place_rejected":
            raise PlaceOrderRejectedError("Order was rejected by the restaurant.")

        self._order_seq += 1
        result = OrderResult(
            provider_order_ref=f"sim-{self._order_seq:04d}-{idempotency_key[:8]}",
            status="SIMULATED",
            total_paise=int(cart["total_paise"]),
            placed_at=datetime.now(UTC).isoformat(),
        )
        self._orders_by_key[idempotency_key] = result
        self._cart_quantities.clear()
        return result
