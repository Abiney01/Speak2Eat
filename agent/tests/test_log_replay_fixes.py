"""Replay and regression tests for the spicy-lunch recommendation failure log."""

from __future__ import annotations

import pytest

from gate import CheckoutState
from recommender import TasteProfile, filter_menu_items, recommend_restaurants
from tools import MockFoodProvider, ToolDispatcher


@pytest.mark.asyncio
async def test_replay_spicy_lunch_log_turns() -> None:
    """Replay the logged turn sequence with saved veg diet and per-order budget 200-400 INR.

    Covers:
    1. Saved veg diet + budget_min_paise=20000 never hides spicy South Indian veg dishes (< 200 INR).
    2. Requesting non-veg Chettinad keeps saved veg diet, relaxes cuisine in the same turn,
       and explains both what was relaxed and that saved veg diet was kept.
    3. Later calls with cuisine=None ("other dishes", broader search) do NOT stay stuck on 'south indian'.
    4. Repeating the exact same empty search is avoided.
    """
    provider = MockFoodProvider(include_fixtures=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    profile = TasteProfile(
        diet="veg",
        cuisines=("north indian", "continental", "street food"),
        budget_min_paise=20000,
        budget_max_paise=40000,
    )
    dispatcher = ToolDispatcher(provider, state, taste_profile=profile)

    # Turn 1: "i wanna try some spicy lunch" — straight to veg spicy dishes, none hidden by budget_min
    turn1 = await dispatcher.call(
        "get_recommendations",
        {
            "mood": "spicy_craving",
            "restaurant_count": 5,
            "dishes_per_restaurant": 2,
            "spice": "high",
        },
    )
    assert "No matching" not in turn1
    assert "diet=non_veg" not in turn1
    # Podi idli (100 INR) and Mysore masala dosa (140 INR) must NOT be hidden by budget_min=200
    assert ("Podi idli" in turn1 or "Mysore masala dosa" in turn1 or "Chana masala" in turn1)

    # Turn 2: "non-veg" with cuisine="chettinad" — veg diet blocks non-veg, relaxes cuisine if needed
    dispatcher.reset_turn()
    turn2 = await dispatcher.call(
        "get_recommendations",
        {
            "mood": "spicy_craving",
            "restaurant_count": 5,
            "dishes_per_restaurant": 2,
            "cuisine": "chettinad",
            "spice": "high",
            "diet": "non_veg",
        },
    )
    assert "diet=non_veg" not in turn2
    assert "veg diet blocks non-veg" in turn2.lower()

    # Turn 3: "yes" -> south indian veg spicy
    dispatcher.reset_turn()
    turn3 = await dispatcher.call(
        "get_recommendations",
        {
            "mood": "spicy_craving",
            "restaurant_count": 5,
            "dishes_per_restaurant": 2,
            "cuisine": "south indian",
            "spice": "high",
            "diet": "veg",
        },
    )
    assert "No matching" not in turn3
    assert "diet=non_veg" not in turn3

    # Turn 4: accepting broader search (cuisine=None) must NOT stay stuck on south indian
    dispatcher.reset_turn()
    turn4 = await dispatcher.call(
        "get_recommendations",
        {
            "mood": "spicy_craving",
            "restaurant_count": 5,
            "dishes_per_restaurant": 2,
            "cuisine": None,
            "spice": "high",
            "diet": "veg",
        },
    )
    assert "filtered to cuisine 'south indian'" not in turn4.lower()
    assert "No matching" not in turn4
    assert ("Amritsar Courtyard" in turn4 or "Red Lantern Wok" in turn4 or "Green Bowl Cafe" in turn4)

    # Turn 5: "other dishes" (cuisine=None, distinct_cuisines=True) also has no stuck south indian filter
    dispatcher.reset_turn()
    turn5 = await dispatcher.call(
        "get_recommendations",
        {
            "restaurant_count": 5,
            "dishes_per_restaurant": 2,
            "cuisine": None,
            "distinct_cuisines": True,
            "diet": "veg",
        },
    )
    assert "filtered to cuisine 'south indian'" not in turn5.lower()
    assert "Matched " in turn5

    # Turn 6: "no suggest based on my preferences" -> north indian veg
    dispatcher.reset_turn()
    turn6 = await dispatcher.call(
        "get_recommendations",
        {
            "restaurant_count": 5,
            "dishes_per_restaurant": 2,
            "cuisine": "north indian",
            "diet": "veg",
        },
    )
    assert "Punjab Grill" in turn6 or "Amritsar Courtyard" in turn6

    # Turn 7: add Paneer Tikka and look up naan
    dispatcher.reset_turn()
    add_out = await dispatcher.call("add_to_cart", {"item_id": "paneer-tikka", "quantity": 1})
    assert "Paneer Tikka" in add_out
    menu_out = await dispatcher.call("get_menu", {"restaurant_id": "rest-punjab", "query": "naan"})
    assert "Garlic Naan" in menu_out

    # Turn 8: add Garlic Naan
    dispatcher.reset_turn()
    add_naan = await dispatcher.call("add_to_cart", {"item_id": "naan-garlic", "quantity": 1})
    assert "Garlic Naan" in add_naan
    assert "365" in add_naan


@pytest.mark.asyncio
async def test_show_me_more_keeps_same_cuisine() -> None:
    """'Show me more' (exclude_already_offered=True) preserves the active cuisine filter."""
    provider = MockFoodProvider(include_fixtures=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state, taste_profile=TasteProfile(diet="veg"))

    first = await dispatcher.call(
        "get_recommendations",
        {
            "cuisine": "south indian",
            "restaurant_count": 1,
            "dishes_per_restaurant": 1,
        },
    )
    assert "South Indian" in first
    assert "Matched 1 of 1" in first

    dispatcher.reset_turn()
    more = await dispatcher.call(
        "get_recommendations",
        {
            "exclude_already_offered": True,
            "restaurant_count": 1,
            "dishes_per_restaurant": 1,
        },
    )
    # Still scoped to South Indian, NOT broadened to North Indian / Chinese
    assert "South Indian" in more
    assert "Punjab Grill" not in more
    assert "Red Lantern Wok" not in more


@pytest.mark.asyncio
async def test_empty_cuisine_relaxes_in_same_turn_and_keeps_allergies() -> None:
    """When a requested cuisine has no matches, relax cuisine in the same turn but keep diet & allergies."""
    provider = MockFoodProvider(include_fixtures=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    # User is veg with dairy allergy; searching a non-existent cuisine must relax cuisine only
    profile = TasteProfile(diet="veg", allergies=("dairy",))
    dispatcher = ToolDispatcher(provider, state, taste_profile=profile)

    out = await dispatcher.call(
        "get_recommendations",
        {
            "cuisine": "mexican",
            "restaurant_count": 2,
            "dishes_per_restaurant": 2,
        },
    )
    assert "broadened to all cuisines" in out.lower()
    assert "mexican" in out.lower()
    assert "diet=non_veg" not in out
    # Dairy allergy strictly preserved
    assert "Paneer" not in out
    assert "Butter Chicken" not in out
    assert "Dal Makhani" not in out


@pytest.mark.asyncio
async def test_per_search_max_price_rupees_not_sticky() -> None:
    """Explicit price limit ('under 150') applies only to that search and never hides later dishes."""
    provider = MockFoodProvider(fixtures_only=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state, taste_profile=TasteProfile(diet="veg"))

    under_150 = await dispatcher.call(
        "get_recommendations",
        {
            "cuisine": "south indian",
            "max_price_rupees": 150,
            "restaurant_count": 2,
            "dishes_per_restaurant": 3,
        },
    )
    assert "Matched " in under_150
    assert "Dakshin Tiffin House" in under_150
    assert "price=70" in under_150 or "price=110" in under_150 or "price=120" in under_150

    # Asking under 150 for North Indian returns only items <= 150 (drinks) or relaxes
    dispatcher.reset_turn()
    north_under_150 = await dispatcher.call(
        "get_recommendations",
        {
            "cuisine": "north indian",
            "max_price_rupees": 150,
            "restaurant_count": 2,
            "dishes_per_restaurant": 2,
        },
    )
    assert "Matched " in north_under_150
    assert "price=220" not in north_under_150
    assert "price=260" not in north_under_150

    # Next search without max_price_rupees is NOT constrained to 150
    dispatcher.reset_turn()
    unbounded = await dispatcher.call(
        "get_recommendations",
        {
            "cuisine": "north indian",
            "restaurant_count": 1,
            "dishes_per_restaurant": 2,
        },
    )
    assert "Amritsar Courtyard" in unbounded
    assert "price=220" in unbounded or "price=260" in unbounded or "price=250" in unbounded or "price=190" in unbounded


@pytest.mark.asyncio
async def test_max_price_rupees_kept_for_show_me_more_dropped_for_new_search() -> None:
    """max_price_rupees stays active on exclude_already_offered=True and drops on a new search."""
    import re

    provider = MockFoodProvider(include_fixtures=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state, taste_profile=TasteProfile(diet="veg"))

    first = await dispatcher.call(
        "get_recommendations",
        {
            "max_price_rupees": 120,
            "restaurant_count": 1,
            "dishes_per_restaurant": 2,
        },
    )
    assert "Matched 1 of 1" in first
    first_prices = [int(p) for p in re.findall(r"price=(\d+)", first)]
    assert first_prices and all(p <= 120 for p in first_prices)

    # "show me more" in the same search keeps max_price_rupees=120
    dispatcher.reset_turn()
    more = await dispatcher.call(
        "get_recommendations",
        {
            "exclude_already_offered": True,
            "restaurant_count": 1,
            "dishes_per_restaurant": 2,
        },
    )
    assert "Matched 1 of 1" in more
    more_prices = [int(p) for p in re.findall(r"price=(\d+)", more)]
    assert more_prices and all(p <= 120 for p in more_prices)

    # A new search without exclude_already_offered drops max_price_rupees=120
    dispatcher.reset_turn()
    new_search = await dispatcher.call(
        "get_recommendations",
        {
            "cuisine": "north indian",
            "restaurant_count": 1,
            "dishes_per_restaurant": 2,
        },
    )
    assert "Matched 1 of 1" in new_search
    new_prices = [int(p) for p in re.findall(r"price=(\d+)", new_search)]
    assert any(p > 120 for p in new_prices)


def test_budget_max_marks_over_budget_and_ranks_within_first() -> None:
    """budget_min/max never hide dishes; dishes > budget_max are marked over_budget=True."""
    restaurants = [
        {"id": "r1", "name": "Test Kitchen", "cuisines": ["North Indian"]},
    ]
    menus = {
        "r1": [
            {
                "id": "d_exp",
                "restaurant_id": "r1",
                "name": "Expensive Paneer",
                "price_paise": 30000,
                "veg": True,
                "diet": "veg",
                "spice": "hot",
                "allergens": [],
                "available": True,
                "category": "food",
            },
            {
                "id": "d_cheap",
                "restaurant_id": "r1",
                "name": "Budget Chana",
                "price_paise": 10000,
                "veg": True,
                "diet": "veg",
                "spice": "medium",
                "allergens": [],
                "available": True,
                "category": "food",
            },
        ]
    }
    profile = TasteProfile(diet="veg", budget_min_paise=15000, budget_max_paise=20000)

    eligible = filter_menu_items(menus["r1"], profile)
    assert {i["id"] for i in eligible} == {"d_exp", "d_cheap"}

    res = recommend_restaurants(restaurants, menus, profile, restaurant_count=1, dishes_per_restaurant=2)
    assert res.matched_count == 1
    dishes = res.groups[0].dishes
    assert len(dishes) == 2
    assert dishes[0].item_id == "d_cheap"
    assert dishes[0].over_budget is False
    assert dishes[1].item_id == "d_exp"
    assert dishes[1].over_budget is True
