"""Replay tests for cart-restaurant context, course-based pairings, and sticky cart default."""

from __future__ import annotations

from typing import Any

import pytest

from gate import CheckoutState
from recommender import TasteProfile
from tools import MockFoodProvider, ToolDispatcher


@pytest.mark.asyncio
async def test_replay_paneer_tikka_in_cart_pairings_naan_and_menu() -> None:
    """Replay: Amritsar browsed earlier, Paneer Tikka (Punjab Grill) in cart -> everything stays on Punjab Grill."""
    provider = MockFoodProvider(include_fixtures=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    profile = TasteProfile(diet="veg")

    async def empty_pairings(_item_id: str, _rest_id: str | None) -> list[dict[str, Any]]:
        return []

    dispatcher = ToolDispatcher(
        provider,
        state,
        taste_profile=profile,
        on_get_pairings=empty_pairings,
    )

    # User browsed Amritsar Courtyard earlier
    await dispatcher.call("get_menu", {"restaurant_id": "rest_punjab"})

    # Add Paneer Tikka (Punjab Grill) to cart
    await dispatcher.call("get_menu", {"restaurant_id": "rest-punjab"})
    cart_out = await dispatcher.call("add_to_cart", {"item_id": "paneer-tikka", "quantity": 1})
    assert "Punjab Grill" in cart_out
    assert "restaurant_id=rest-punjab" in cart_out

    # Turn 1: pairings with no history -> safe bread/drink from Punjab Grill, not claiming co-orders
    dispatcher.reset_turn()
    pairings_out = await dispatcher.call("get_pairings", {"item_id": "paneer-tikka"})
    assert "not based on past orders" in pairings_out.lower()
    assert "Garlic Naan" in pairings_out
    assert "Mango Lassi" in pairings_out
    assert "Paneer Tikka" not in pairings_out  # already in cart
    assert "Chicken Dum Biryani" not in pairings_out  # blocked by veg diet

    # Turn 2: "something like naan" with no restaurant_id -> finds Garlic Naan on Punjab Grill
    dispatcher.reset_turn()
    naan_out = await dispatcher.call("get_menu", {"query": "naan"})
    assert "Garlic Naan" in naan_out
    assert "id=naan-garlic" in naan_out

    # Turn 3: "list the menu" with no restaurant_id -> Punjab Grill, NOT Amritsar Courtyard
    dispatcher.reset_turn()
    menu_out = await dispatcher.call("get_menu", {})
    assert "Butter Chicken" in menu_out or "Garlic Naan" in menu_out
    assert "Laal maas" not in menu_out

    # Turn 4: explicitly ask about Amritsar Courtyard -> uses it for THAT question only
    dispatcher.reset_turn()
    other_out = await dispatcher.call("get_menu", {"restaurant_id": "rest_punjab"})
    assert "Dal makhani with jeera rice" in other_out

    # Turn 5: next get_menu() with no restaurant_id STILL defaults to Punjab Grill!
    dispatcher.reset_turn()
    back_out = await dispatcher.call("get_menu", {})
    assert "Garlic Naan" in back_out
    assert "Laal maas" not in back_out


@pytest.mark.asyncio
async def test_pairings_skip_missing_course_and_cart_items_and_prefer_history() -> None:
    class _CourseTestProvider(MockFoodProvider):
        async def get_menu(self, restaurant_id: str) -> list[dict[str, Any]]:
            return [
                {"id": "m1", "restaurant_id": restaurant_id, "name": "Paneer Tikka", "price_paise": 26000, "veg": True, "diet": "veg", "allergens": [], "course": "main", "available": True},
                {"id": "b1", "restaurant_id": restaurant_id, "name": "Butter Naan", "price_paise": 7000, "veg": True, "diet": "veg", "allergens": [], "course": "bread", "available": True},
                {"id": "x1", "restaurant_id": restaurant_id, "name": "Mystery Special", "price_paise": 9000, "veg": True, "diet": "veg", "allergens": [], "course": None, "available": True},
            ]

    provider = _CourseTestProvider(include_fixtures=False)
    await provider.add_to_cart("dosa-masala", 1)  # rest-sagar cart
    state = CheckoutState(user_id="user-1", session_id="sess-1")

    async def empty_pairings(_item_id: str, _rest_id: str | None) -> list[dict[str, Any]]:
        return []

    dispatcher = ToolDispatcher(provider, state, on_get_pairings=empty_pairings)
    out = await dispatcher.call("get_pairings", {"item_id": "m1"})
    assert "Butter Naan" in out
    assert "Mystery Special" not in out  # course is None -> never suggested as pairing

    # History pairings come first and still exclude items already in cart
    async def hist_pairings(_item_id: str, _rest_id: str | None) -> list[dict[str, Any]]:
        return [
            {"itemId": "dosa-masala", "name": "Masala Dosa", "coOccurrenceCount": 5},  # in cart -> excluded
            {"itemId": "b1", "name": "Butter Naan", "coOccurrenceCount": 3},
        ]

    dispatcher2 = ToolDispatcher(provider, state, on_get_pairings=hist_pairings)
    hist_out = await dispatcher2.call("get_pairings", {"item_id": "m1"})
    assert "Butter Naan" in hist_out
    assert "count=3" in hist_out
    assert "Masala Dosa" not in hist_out


@pytest.mark.asyncio
async def test_something_like_naan_on_menu_with_no_bread_says_so() -> None:
    provider = MockFoodProvider(include_fixtures=False)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state)

    await dispatcher.call("get_menu", {"restaurant_id": "rest-darshini"})
    out = await dispatcher.call("get_menu", {"query": "naan"})
    assert "no matching items" in out.lower()
