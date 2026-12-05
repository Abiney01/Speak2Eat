"""In-memory MockFoodProvider satisfying the FoodProvider protocol (no real Swiggy calls)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MAX_QUANTITY_PER_ITEM = 10
MAX_ITEMS_PER_CART = 15
DELIVERY_FEE_RUPEES = 30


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


@dataclass(frozen=True)
class _Restaurant:
    id: str
    name: str
    cuisine: str
    description: str


@dataclass(frozen=True)
class _Dish:
    id: str
    restaurant_id: str
    name: str
    price: int  # integer rupees
    veg: bool


_RESTAURANTS: tuple[_Restaurant, ...] = (
    _Restaurant(
        id="rest-sagar",
        name="Sagar Ratna",
        cuisine="South Indian",
        description="Dosas, idlis, and filter coffee",
    ),
    _Restaurant(
        id="rest-punjab",
        name="Punjab Grill",
        cuisine="North Indian",
        description="Tandoor classics, curries, and biryanis",
    ),
)

_DISHES: tuple[_Dish, ...] = (
    # Sagar Ratna (6 dishes)
    _Dish(id="dosa-masala", restaurant_id="rest-sagar", name="Masala Dosa", price=140, veg=True),
    _Dish(id="idli-sambar", restaurant_id="rest-sagar", name="Idli Sambar", price=90, veg=True),
    _Dish(id="vada-medu", restaurant_id="rest-sagar", name="Medu Vada", price=95, veg=True),
    _Dish(id="uttapam-onion", restaurant_id="rest-sagar", name="Onion Uttapam", price=130, veg=True),
    _Dish(id="pongal-ven", restaurant_id="rest-sagar", name="Ven Pongal", price=115, veg=True),
    _Dish(id="coffee-filter", restaurant_id="rest-sagar", name="Filter Coffee", price=60, veg=True),
    # Punjab Grill (6 dishes)
    _Dish(id="paneer-tikka", restaurant_id="rest-punjab", name="Paneer Tikka", price=260, veg=True),
    _Dish(id="butter-chicken", restaurant_id="rest-punjab", name="Butter Chicken", price=320, veg=False),
    _Dish(id="dal-makhani", restaurant_id="rest-punjab", name="Dal Makhani", price=240, veg=True),
    _Dish(id="naan-garlic", restaurant_id="rest-punjab", name="Garlic Naan", price=75, veg=True),
    _Dish(id="biryani-chicken", restaurant_id="rest-punjab", name="Chicken Dum Biryani", price=290, veg=False),
    _Dish(id="lassi-mango", restaurant_id="rest-punjab", name="Mango Lassi", price=110, veg=True),
)

_DISHES_BY_ID: dict[str, _Dish] = {dish.id: dish for dish in _DISHES}


class MockFoodProvider:
    """In-memory mock food provider with a fixed menu of 2 restaurants and 12 Indian dishes."""

    provider_name: str = "mock"

    def __init__(self) -> None:
        self._cart_quantities: dict[str, int] = {}

    def search_restaurants(self, query: str, cuisine: str | None = None) -> list[dict[str, Any]]:
        """Search fixed restaurants by query (matching name, description, cuisine, or dishes)."""
        q = query.strip().lower()
        c = cuisine.strip().lower() if cuisine else None
        results: list[dict[str, Any]] = []

        for restaurant in _RESTAURANTS:
            if c and c not in restaurant.cuisine.lower():
                continue

            dish_names = [d.name.lower() for d in _DISHES if d.restaurant_id == restaurant.id]
            haystack = " ".join(
                [restaurant.name.lower(), restaurant.description.lower(), restaurant.cuisine.lower(), *dish_names]
            )
            if not q or q in ("*", "all") or q in haystack:
                results.append(
                    {
                        "id": restaurant.id,
                        "name": restaurant.name,
                        "cuisine": restaurant.cuisine,
                        "description": restaurant.description,
                    }
                )
        return results

    def get_menu(self, restaurant_id: str) -> list[dict[str, Any]]:
        """Return menu items for the given restaurant_id."""
        return [
            {
                "id": dish.id,
                "restaurant_id": dish.restaurant_id,
                "name": dish.name,
                "price": dish.price,
                "veg": dish.veg,
            }
            for dish in _DISHES
            if dish.restaurant_id == restaurant_id
        ]

    def add_to_cart(self, item_id: str, quantity: int | None = 1) -> dict[str, Any]:
        """Add quantity of item_id to the cart (null becomes 1; negatives rejected)."""
        dish = _DISHES_BY_ID.get(item_id)
        if dish is None:
            raise ValueError(f"Unknown item_id: {item_id}")

        qty = _normalize_quantity(quantity)
        existing = self._cart_quantities.get(item_id, 0)
        if existing == 0 and len(self._cart_quantities) >= MAX_ITEMS_PER_CART:
            raise ValueError(f"Cart cannot exceed {MAX_ITEMS_PER_CART} distinct items")

        new_qty = existing + qty
        if new_qty > MAX_QUANTITY_PER_ITEM:
            raise ValueError(f"quantity cannot exceed {MAX_QUANTITY_PER_ITEM}")

        self._cart_quantities[item_id] = new_qty
        return self.get_cart()

    def remove_from_cart(self, item_id: str) -> dict[str, Any]:
        """Remove item_id from the cart completely."""
        self._cart_quantities.pop(item_id, None)
        return self.get_cart()

    def set_cart_item_quantity(self, item_id: str, quantity: int | None) -> dict[str, Any]:
        """Set explicit quantity for item_id in the cart (null becomes 1; negatives rejected)."""
        dish = _DISHES_BY_ID.get(item_id)
        if dish is None:
            raise ValueError(f"Unknown item_id: {item_id}")

        qty = _normalize_quantity(quantity)
        if item_id not in self._cart_quantities and len(self._cart_quantities) >= MAX_ITEMS_PER_CART:
            raise ValueError(f"Cart cannot exceed {MAX_ITEMS_PER_CART} distinct items")

        self._cart_quantities[item_id] = qty
        return self.get_cart()

    def get_cart(self) -> dict[str, Any]:
        """Return a fresh snapshot of the current cart with integer rupee totals."""
        items: list[dict[str, Any]] = []
        subtotal = 0
        for item_id, qty in self._cart_quantities.items():
            dish = _DISHES_BY_ID[item_id]
            subtotal += dish.price * qty
            items.append(
                {
                    "id": dish.id,
                    "name": dish.name,
                    "quantity": qty,
                    "price": dish.price,
                }
            )

        fees = DELIVERY_FEE_RUPEES if items else 0
        return {
            "provider": self.provider_name,
            "items": items,
            "subtotal": subtotal,
            "fees": fees,
            "total": subtotal + fees,
        }
