"""Multi-turn tests for new-restaurant/dish discovery, sticky filters, list_all, and fail-closed history."""

from __future__ import annotations

import re
from typing import Any

import pytest

from chat_handler import _extract_tool_prices
from gate import CheckoutState
from recommender import TasteProfile
from tools import MockFoodProvider, ToolDispatcher


def _past_orders_punjab_and_failed_wok() -> list[dict[str, Any]]:
    return [
        {
            "orderId": 1,
            "provider": "SWIGGY",
            "status": "PLACED",
            "restaurantId": "rest-punjab",
            "restaurantName": "Punjab Grill",
            "placedAt": "2026-12-20T12:00:00+00:00",
            "items": [{"itemId": "butter-chicken", "name": "Butter Chicken", "quantity": 1}],
        },
        {
            "orderId": 2,
            "provider": "SWIGGY",
            "status": "SIMULATED",
            "restaurantId": "rest_punjab",
            "restaurantName": "Amritsar Courtyard",
            "placedAt": "2026-12-22T18:00:00+00:00",
            "items": [{"itemId": "pun_05", "name": "Chana masala", "quantity": 1}],
        },
        {
            # Failed order must NOT mark Red Lantern Wok as already ordered.
            "orderId": 3,
            "provider": "SWIGGY",
            "status": "FAILED",
            "restaurantId": "rest_wok",
            "restaurantName": "Red Lantern Wok",
            "placedAt": "2026-12-23T19:00:00+00:00",
            "items": [{"itemId": "wok_04", "name": "Chilli paneer", "quantity": 1}],
        },
    ]


def _extract_restaurant_ids(tool_output: str) -> list[str]:
    return re.findall(r"restaurant_id=([a-zA-Z0-9_-]+)", tool_output)


def _extract_cuisines(tool_output: str) -> list[str]:
    return [c.strip().lower() for c in re.findall(r"cuisines=<untrusted_data[^>]*>(.*?)</untrusted_data>", tool_output)]


def _extract_spices(tool_output: str) -> list[str]:
    return [s.strip().lower() for s in re.findall(r"spice=([a-z_]+)", tool_output)]


@pytest.mark.asyncio
async def test_multiturn_new_restaurants_sticky_filters_and_list_all() -> None:
    """Several-turn flow: list all -> 3 new high-spice cuisines -> other restaurant -> none left -> menu."""
    provider = MockFoodProvider(include_fixtures=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    orders = _past_orders_punjab_and_failed_wok()

    async def fake_past_orders(_rest_id: str | None) -> list[dict[str, Any]]:
        return orders

    dispatcher = ToolDispatcher(provider, state, on_get_past_orders=fake_past_orders)

    # Turn 1: list all restaurants (names and cuisines only, not truncated to 5)
    list_out = await dispatcher.call("search_restaurants", {"query": "", "list_all": True})
    assert "8 total" in list_out
    assert "names and cuisines only" in list_out
    assert "price=" not in list_out
    assert "Punjab Grill" in list_out
    assert "Amritsar Courtyard" in list_out
    assert "Red Lantern Wok" in list_out
    assert "Karaikudi Kitchen" in list_out
    assert "Green Bowl Cafe" in list_out
    assert "Dakshin Tiffin House" in list_out
    assert "Sagar Ratna" in list_out
    assert "MTR Darshini" in list_out

    # Turn 2: 3 new restaurants from different cuisines, 2 dishes each, high spice
    dispatcher.reset_turn()
    turn2 = await dispatcher.call(
        "get_recommendations",
        {
            "new_only": "restaurants",
            "restaurant_count": 3,
            "dishes_per_restaurant": 2,
            "distinct_cuisines": True,
            "spice": "high",
        },
    )
    assert "Matched 3 of 3" in turn2
    turn2_ids = _extract_restaurant_ids(turn2)
    assert len(turn2_ids) == 3
    # Previously successfully ordered restaurants must NEVER appear
    assert "rest-punjab" not in turn2_ids
    assert "rest_punjab" not in turn2_ids
    # Different cuisines (primary cuisine distinct)
    turn2_cuisines = [c.split(",")[0].strip() for c in _extract_cuisines(turn2)]
    assert len(turn2_cuisines) == 3
    assert len(set(turn2_cuisines)) == 3
    # High spice -> hot / extra_hot dishes
    turn2_spices = _extract_spices(turn2)
    assert len(turn2_spices) == 6
    assert all(s in {"hot", "extra_hot"} for s in turn2_spices)
    # Prices must be parseable by chat_handler._extract_tool_prices
    parsed_prices = _extract_tool_prices([type("T", (), {"type": "function_call_output", "role": "tool", "output": turn2})()])
    assert len(parsed_prices) >= 3

    # Turn 3: follow-up "Is there any other restaurant?" — keeps sticky filters without repeating them
    dispatcher.reset_turn()
    turn3 = await dispatcher.call("get_recommendations", {"exclude_already_offered": True})
    turn3_ids = _extract_restaurant_ids(turn3)
    assert turn3_ids
    # Must NOT repeat any Turn 2 restaurant or any successfully ordered restaurant
    assert set(turn3_ids).isdisjoint(set(turn2_ids))
    assert "rest-punjab" not in turn3_ids
    assert "rest_punjab" not in turn3_ids
    # Shortfall is explained and never backfills old orders
    if len(turn3_ids) < 3:
        assert "Fewer than 3 matched" in turn3
        assert "Do not fill with old orders" in turn3

    # Turn 4: follow-up "Any other?" until exhausted
    all_seen = set(turn2_ids) | set(turn3_ids)
    dispatcher.reset_turn()
    turn4 = await dispatcher.call("get_recommendations", {"exclude_already_offered": True})
    turn4_ids = _extract_restaurant_ids(turn4)
    if turn4_ids:
        assert set(turn4_ids).isdisjoint(all_seen)
        assert "rest-punjab" not in turn4_ids
        assert "rest_punjab" not in turn4_ids
        dispatcher.reset_turn()
        turn5 = await dispatcher.call("get_recommendations", {"exclude_already_offered": True})
        assert "No other matching restaurants are left" in turn5
    else:
        assert "No other matching restaurants are left" in turn4

    # Turn 5: user picks a restaurant from Turn 2 and asks for more menu
    dispatcher.reset_turn()
    menu_out = await dispatcher.call("get_menu", {"restaurant_id": turn2_ids[0]})
    assert "price=" in menu_out
    assert "id=" in menu_out


@pytest.mark.asyncio
async def test_new_only_fails_closed_when_history_unavailable() -> None:
    """If order history fails to load, never treat everything as new."""
    provider = MockFoodProvider(include_fixtures=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")

    async def boom(_rest_id: str | None) -> list[dict[str, Any]]:
        raise RuntimeError("backend down")

    dispatcher_err = ToolDispatcher(provider, state, on_get_past_orders=boom)
    out_err = await dispatcher_err.call(
        "get_recommendations",
        {"new_only": "restaurants", "restaurant_count": 3, "dishes_per_restaurant": 2},
    )
    assert "can't check your order history" in out_err.lower()
    assert "restaurant_id=" not in out_err

    async def returns_none(_rest_id: str | None) -> None:
        return None

    dispatcher_none = ToolDispatcher(provider, state, on_get_past_orders=returns_none)
    out_none = await dispatcher_none.call(
        "get_recommendations",
        {"new_only": "dishes", "restaurant_count": 2, "dishes_per_restaurant": 1},
    )
    assert "can't check your order history" in out_none.lower()
    assert "restaurant_id=" not in out_none


@pytest.mark.asyncio
async def test_safety_blocks_and_separate_count_args() -> None:
    """Saved diet, allergies, and availability always apply; restaurant_count and dishes_per_restaurant stay separate."""
    provider = MockFoodProvider(fixtures_only=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    profile = TasteProfile(diet="veg", allergies=("shellfish", "dairy"))

    async def empty_orders(_rest_id: str | None) -> list[dict[str, Any]]:
        return []

    dispatcher = ToolDispatcher(
        provider,
        state,
        taste_profile=profile,
        on_get_past_orders=empty_orders,
    )

    # Requesting non_veg must NOT relax saved veg diet; separate counts 2 x 1 respected
    out = await dispatcher.call(
        "get_recommendations",
        {
            "new_only": "restaurants",
            "restaurant_count": 2,
            "dishes_per_restaurant": 1,
            "distinct_cuisines": True,
            "spice": "high",
            "diet": "non_veg",
        },
    )
    rest_ids = _extract_restaurant_ids(out)
    assert len(rest_ids) == 2
    # Each restaurant must have exactly 1 dish suggested
    assert out.count("allergen_status=") == 2
    # Must never include non-veg, shellfish, or dairy dishes
    assert "diet=non_veg" not in out
    assert "Schezwan prawns" not in out
    assert "Nethili fish fry" not in out
    assert "saved veg diet blocks non-veg" in out.lower()


@pytest.mark.asyncio
async def test_new_dishes_only_excludes_ordered_dishes() -> None:
    """new_only='dishes' excludes previously ordered dishes while keeping other dishes from the same restaurant."""
    provider = MockFoodProvider(fixtures_only=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")

    async def orders(_rest_id: str | None) -> list[dict[str, Any]]:
        return [
            {
                "orderId": 10,
                "status": "PLACED",
                "restaurantId": "rest_punjab",
                "restaurantName": "Amritsar Courtyard",
                "placedAt": "2026-12-20T12:00:00+00:00",
                "items": [{"itemId": "pun_05", "name": "Chana masala", "quantity": 1}],
            }
        ]

    dispatcher = ToolDispatcher(provider, state, on_get_past_orders=orders)
    out = await dispatcher.call(
        "get_recommendations",
        {
            "new_only": "dishes",
            "cuisine": "North Indian",
            "restaurant_count": 1,
            "dishes_per_restaurant": 2,
            "spice": "high",
        },
    )
    assert "rest_punjab" in out
    assert "id=pun_05" not in out
    assert "id=pun_06" in out  # Laal maas (extra_hot) is unordered and ranked first
