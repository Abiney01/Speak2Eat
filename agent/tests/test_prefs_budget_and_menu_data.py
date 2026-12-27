"""Tests for get_preferences reload, edge-triggered budget warnings, and get_menu safety metadata."""

from __future__ import annotations

from typing import Any

import pytest

from gate import CheckoutState
from recommender import TasteProfile
from tools import ALLOWED_MODEL_TOOLS, MockFoodProvider, ToolDispatcher


@pytest.mark.asyncio
async def test_get_preferences_reads_all_fields_and_reloads_on_retry() -> None:
    assert "get_preferences" in ALLOWED_MODEL_TOOLS
    provider = MockFoodProvider(include_fixtures=False)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    attempts = 0

    async def reload_fn() -> bool:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return False
        dispatcher.set_taste_profile(
            TasteProfile(
                diet="veg",
                allergies=("peanuts", "dairy"),
                dislikes=("mushroom",),
                spice_level="spicy",
                cuisines=("south_indian",),
                budget_min_paise=20000,
                budget_max_paise=40000,
            )
        )
        dispatcher.set_profile_loaded(True)
        return True

    dispatcher = ToolDispatcher(
        provider,
        state,
        taste_profile=TasteProfile(),
        profile_loaded=False,
        on_reload_preferences=reload_fn,
    )

    # First attempt fails: says what failed and must not ask about mood
    out_fail = await dispatcher.call("get_preferences", {})
    assert "profile lookup failed" in out_fail.lower()
    assert "do not ask about mood" in out_fail.lower()

    # Retry ("try again") reloads and returns all 6 fields
    dispatcher.reset_turn()
    out_ok = await dispatcher.call("get_preferences", {})
    assert "diet=veg" in out_ok
    assert "allergies=peanuts, dairy" in out_ok
    assert "dislikes=mushroom" in out_ok
    assert "spice_level=spicy" in out_ok
    assert "cuisines=south_indian" in out_ok
    assert "budget=200-400 rupees" in out_ok


@pytest.mark.asyncio
async def test_budget_warning_is_edge_triggered_in_paise_and_never_blocks() -> None:
    provider = MockFoodProvider(include_fixtures=False)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    profile = TasteProfile(budget_min_paise=20000, budget_max_paise=40000)
    dispatcher = ToolDispatcher(provider, state, taste_profile=profile)

    await dispatcher.call("get_menu", {"restaurant_id": "rest-punjab"})
    # Paneer Tikka = 26000 + fees 3000 = 29000 <= 40000 -> no warning
    r1 = await dispatcher.call("add_to_cart", {"item_id": "paneer-tikka", "quantity": 1})
    assert "over your maximum budget" not in r1.lower()

    # +1 Paneer Tikka = 52000 + 3000 = 55000 > 40000 (150 over) -> warns ONCE, does NOT block
    r2 = await dispatcher.call("add_to_cart", {"item_id": "paneer-tikka", "quantity": 1})
    assert "150 rupees over your maximum budget of 400" in r2.lower()
    assert "do not block" in r2.lower()

    # +1 Garlic Naan while STILL over -> must NOT repeat warning
    r3 = await dispatcher.call("add_to_cart", {"item_id": "naan-garlic", "quantity": 1})
    assert "over your maximum budget" not in r3.lower()

    # Drop back within budget (set Paneer Tikka qty=1 -> 26000 + 7500 + 3000 = 36500 <= 40000)
    dispatcher.reset_turn()
    r4 = await dispatcher.call("set_cart_item_quantity", {"item_id": "paneer-tikka", "quantity": 1})
    assert "over your maximum budget" not in r4.lower()

    # Cross over budget AGAIN -> warns once again!
    r5 = await dispatcher.call("add_to_cart", {"item_id": "dal-makhani", "quantity": 1})
    assert "over your maximum budget of 400" in r5.lower()

    # Checkout still succeeds (never blocked)
    chk = await dispatcher.call("request_checkout", {})
    assert "tap confirm" in chk.lower()
    assert "over your maximum budget" not in chk.lower()  # already warned on this crossing


@pytest.mark.asyncio
async def test_no_budget_warning_when_max_budget_unset() -> None:
    provider = MockFoodProvider(include_fixtures=False)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state, taste_profile=TasteProfile(budget_max_paise=None))

    await dispatcher.call("get_menu", {"restaurant_id": "rest-punjab"})
    out = await dispatcher.call("add_to_cart", {"item_id": "butter-chicken", "quantity": 3})
    assert "over your maximum budget" not in out.lower()


@pytest.mark.asyncio
async def test_get_menu_exposes_dish_diet_allergens_and_unknown_never_guessed() -> None:
    provider = MockFoodProvider(fixtures_only=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state)

    menu_out = await dispatcher.call("get_menu", {"restaurant_id": "rest_green"})
    assert "Chocolate brownie" in menu_out
    assert "diet=egg" in menu_out
    assert "allergens=eggs,dairy,gluten" in menu_out

    class _UnknownMenuProvider(MockFoodProvider):
        async def get_menu(self, restaurant_id: str) -> list[dict[str, Any]]:
            return [{"id": "unk-1", "restaurant_id": restaurant_id, "name": "Mystery Dish", "price_paise": 15000}]

    unk_dispatcher = ToolDispatcher(_UnknownMenuProvider(fixtures_only=True), state)
    unk_out = await unk_dispatcher.call("get_menu", {"restaurant_id": "rest_green"})
    assert "diet=unknown" in unk_out
    assert "allergens=unknown" in unk_out


@pytest.mark.asyncio
async def test_spicy_veg_recommends_without_mood() -> None:
    provider = MockFoodProvider(fixtures_only=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state, taste_profile=TasteProfile(diet="veg"))

    out = await dispatcher.call(
        "get_recommendations",
        {"diet": "veg", "spice": "high", "restaurant_count": 2, "dishes_per_restaurant": 1, "distinct_cuisines": True},
    )
    assert "Matched 2 of 2" in out
    assert "diet=non_veg" not in out
    assert "spice=hot" in out or "spice=extra_hot" in out
