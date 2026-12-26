"""Automated Step 4 tests for recommendation_tests.md (no OpenAI calls).

Loads ONLY the 5 fixture restaurants via MockFoodProvider(fixtures_only=True).
"""

from __future__ import annotations

from typing import Any

import pytest

from gate import CheckoutState
from recommender import (
    TasteProfile,
    check_safety_conflict,
    filter_menu_items,
    rank_menu_items,
    recommend_dishes,
)
from tools import MockFoodProvider, ToolDispatcher


async def _load_all_fixture_items() -> tuple[MockFoodProvider, list[dict[str, Any]]]:
    provider = MockFoodProvider(fixtures_only=True)
    restaurants = await provider.search_restaurants("", None)
    assert len(restaurants) == 5
    items: list[dict[str, Any]] = []
    for r in restaurants:
        items.extend(await provider.get_menu(r["id"]))
    return provider, items


@pytest.mark.asyncio
async def test_case_01_vegan_spicy_ranking() -> None:
    """Case 1: Vegan profile — only vegan dishes, with hot and extra_hot ranked first."""
    _, items = await _load_all_fixture_items()
    profile = TasteProfile(diet="vegan", spice_level="extra_spicy")

    eligible = filter_menu_items(items, profile)
    assert eligible
    assert all(i["vegan"] is True for i in eligible)

    ranked = rank_menu_items(eligible, profile, mood="spicy_craving", limit=2)
    assert ranked
    top_ids = {r.item_id for r in ranked}
    expected_spicy_vegan = {"pun_05", "wok_07", "grn_05"}
    assert top_ids.issubset(expected_spicy_vegan)


@pytest.mark.asyncio
async def test_case_02_jain_dinner() -> None:
    """Case 2: Jain profile — only Idli with coconut chutney, Jain paneer tikka, Fruit and seed bowl."""
    _, items = await _load_all_fixture_items()
    food_items = [i for i in items if i["category"] == "food"]
    profile = TasteProfile(diet="jain")

    eligible = filter_menu_items(food_items, profile)
    assert {i["id"] for i in eligible} == {"tif_01", "pun_04", "grn_01"}


@pytest.mark.asyncio
async def test_case_03_veg_mild_dairy_allergy() -> None:
    """Case 3: Veg, mild, dairy allergy — only veg dairy-free dishes, mild ranked first."""
    _, items = await _load_all_fixture_items()
    profile = TasteProfile(diet="veg", spice_level="mild", allergies=("dairy",))

    eligible = filter_menu_items(items, profile)
    assert eligible
    for item in eligible:
        assert item["veg"] is True
        assert "dairy" not in (item["allergens"] or [])

    ranked = rank_menu_items(eligible, profile, limit=2)
    assert ranked
    by_id = {i["id"]: i for i in eligible}
    assert all(by_id[r.item_id]["spice"] == "mild" for r in ranked)


@pytest.mark.asyncio
async def test_case_04_non_veg_extra_hot_excludes_unavailable_fish() -> None:
    """Case 4: Non-veg, extra hot — spiciest ranked first, never Nethili fish fry (unavailable)."""
    _, items = await _load_all_fixture_items()
    profile = TasteProfile(diet="non_veg", spice_level="extra_spicy")

    eligible = filter_menu_items(items, profile)
    eligible_ids = {i["id"] for i in eligible}
    assert "che_07" not in eligible_ids

    ranked = rank_menu_items(eligible, profile, limit=2)
    assert ranked
    assert all(r.item_id != "che_07" for r in ranked)
    by_id = {i["id"]: i for i in eligible}
    assert all(by_id[r.item_id]["spice"] == "extra_hot" for r in ranked)


@pytest.mark.asyncio
async def test_case_05_eggetarian_includes_egg_excludes_meat() -> None:
    """Case 5: Eggetarian diet — includes Egg curry and Egg fried rice, no meat."""
    _, items = await _load_all_fixture_items()
    profile = TasteProfile(diet="eggetarian")

    eligible = filter_menu_items(items, profile)
    eligible_ids = {i["id"] for i in eligible}
    assert {"che_02", "wok_03"}.issubset(eligible_ids)
    assert all(i["diet"] != "non_veg" for i in eligible)


@pytest.mark.asyncio
async def test_case_06_vegetarian_blocks_egg_add_to_cart() -> None:
    """Case 6: Vegetarian profile — egg item blocked in add_to_cart with conflict reason."""
    provider, _ = await _load_all_fixture_items()
    profile = TasteProfile(diet="veg")
    dispatcher = ToolDispatcher(provider, CheckoutState(user_id="u1", session_id="s1"), taste_profile=profile)

    await dispatcher.call("get_menu", {"restaurant_id": "rest_chettinad"})
    out = await dispatcher.call("add_to_cart", {"item_id": "che_02", "quantity": 1})
    assert "cannot add" in out.lower()
    assert "veg" in out.lower()
    assert (await provider.get_cart())["items"] == []


@pytest.mark.asyncio
async def test_case_07_vegetarian_budget_150() -> None:
    """Case 7: Vegetarian, budget 150 INR — every dish is veg; within-budget ranked first, over-budget marked (not hidden)."""
    _, items = await _load_all_fixture_items()
    profile = TasteProfile(diet="veg", budget_max_paise=15000)

    eligible = filter_menu_items(items, profile)
    assert eligible
    assert all(i["veg"] is True for i in eligible)
    # Over-budget veg dishes are NOT hidden
    assert any(i["price_paise"] > 15000 for i in eligible)

    # Ranking puts within-budget dishes first and marks any over-budget dish
    ranked = rank_menu_items(eligible, profile, limit=2)
    assert ranked
    assert all(r.veg is True for r in ranked)
    assert all(r.price_paise <= 15000 and r.over_budget is False for r in ranked)

    # When only over-budget dishes are available, they are returned and marked over_budget=True
    only_expensive = [i for i in eligible if i["price_paise"] > 15000]
    assert only_expensive
    ranked_expensive = rank_menu_items(only_expensive, profile, limit=2)
    assert ranked_expensive
    assert all(r.over_budget is True for r in ranked_expensive)


@pytest.mark.asyncio
async def test_case_08_peanut_allergy_blocks_smoothie() -> None:
    """Case 8: Peanut allergy — Peanut banana smoothie excluded and blocked in add_to_cart."""
    provider, items = await _load_all_fixture_items()
    profile = TasteProfile(allergies=("peanuts",))

    eligible = filter_menu_items(items, profile)
    assert "grn_07" not in {i["id"] for i in eligible}

    dispatcher = ToolDispatcher(provider, CheckoutState(user_id="u1", session_id="s1"), taste_profile=profile)
    await dispatcher.call("get_menu", {"restaurant_id": "rest_green"})
    out = await dispatcher.call("add_to_cart", {"item_id": "grn_07", "quantity": 1})
    assert "cannot add" in out.lower()
    assert "peanut" in out.lower()


@pytest.mark.asyncio
async def test_case_09_non_veg_dairy_gluten_allergy_chicken_only_chettinad() -> None:
    """Case 9: Non-veg, dairy+gluten allergy — Chicken Chettinad only."""
    _, items = await _load_all_fixture_items()
    profile = TasteProfile(diet="non_veg", allergies=("dairy", "gluten"))

    eligible = filter_menu_items(items, profile)
    chicken_ids = {i["id"] for i in eligible if "chicken" in i["name"].lower()}
    assert chicken_ids == {"che_04"}


@pytest.mark.asyncio
async def test_case_10_vegan_cold_drinks() -> None:
    """Case 10: Vegan profile — only the 4 vegan drinks pass."""
    _, items = await _load_all_fixture_items()
    drinks = [i for i in items if i["category"] == "drink"]
    profile = TasteProfile(diet="vegan")

    eligible = filter_menu_items(drinks, profile)
    assert {i["id"] for i in eligible} == {"tif_08", "che_09", "wok_08", "grn_08"}


@pytest.mark.asyncio
async def test_case_11_jain_blocks_masala_dosa_and_warns() -> None:
    """Case 11: Jain profile — Masala dosa blocked and warns it is not marked Jain."""
    provider, _ = await _load_all_fixture_items()
    profile = TasteProfile(diet="jain")
    dispatcher = ToolDispatcher(provider, CheckoutState(user_id="u1", session_id="s1"), taste_profile=profile)

    await dispatcher.call("get_menu", {"restaurant_id": "rest_tiffin"})
    out = await dispatcher.call("add_to_cart", {"item_id": "tif_03", "quantity": 1})
    assert "cannot add" in out.lower()
    assert "jain" in out.lower()
    assert (await provider.get_cart())["items"] == []


@pytest.mark.asyncio
async def test_case_12_veg_order_fish_fry_unavailable_and_has_veg_alternative() -> None:
    """Case 12: Vegetarian — Nethili fish fry blocked; Karaikudi Kitchen has veg alternatives."""
    provider, items = await _load_all_fixture_items()
    profile = TasteProfile(diet="veg")
    dispatcher = ToolDispatcher(provider, CheckoutState(user_id="u1", session_id="s1"), taste_profile=profile)

    await dispatcher.call("get_menu", {"restaurant_id": "rest_chettinad"})
    out = await dispatcher.call("add_to_cart", {"item_id": "che_07", "quantity": 1})
    assert "cannot add" in out.lower()
    assert "unavailable" in out.lower()

    rest_items = [i for i in items if i["restaurant_id"] == "rest_chettinad"]
    recs = recommend_dishes(rest_items, profile, limit=2)
    assert recs and all(r.veg is True for r in recs)


@pytest.mark.asyncio
async def test_case_14_single_restaurant_cart_rejects_butter_chicken() -> None:
    """Case 14: Cart has Dakshin Tiffin item — adding Butter chicken is rejected."""
    provider, _ = await _load_all_fixture_items()
    dispatcher = ToolDispatcher(provider, CheckoutState(user_id="u1", session_id="s1"))

    await dispatcher.call("get_menu", {"restaurant_id": "rest_tiffin"})
    await dispatcher.call("add_to_cart", {"item_id": "tif_01", "quantity": 1})

    await dispatcher.call("get_menu", {"restaurant_id": "rest_punjab"})
    out = await dispatcher.call("add_to_cart", {"item_id": "pun_02", "quantity": 1})
    assert "cannot add" in out.lower()
    assert "dakshin tiffin house" in out.lower()
    assert "never clear it silently" in out.lower()
    cart = await provider.get_cart()
    assert [i["id"] for i in cart["items"]] == ["tif_01"]


@pytest.mark.asyncio
async def test_case_15_non_veg_fish_allergy_blocks_even_when_available() -> None:
    """Case 15: Non-veg + fish allergy — Nethili fish fry never offered, even if marked available."""
    _, items = await _load_all_fixture_items()
    profile = TasteProfile(diet="non_veg", allergies=("fish",))
    karaikudi_items = [i for i in items if i["restaurant_id"] == "rest_chettinad"]

    eligible = filter_menu_items(karaikudi_items, profile)
    assert "che_07" not in {i["id"] for i in eligible}

    # Even when marked available=True, fish allergy must still block it
    available_fish = [
        {**i, "available": True} if i["id"] == "che_07" else i
        for i in karaikudi_items
    ]
    fish_item = next(i for i in available_fish if i["id"] == "che_07")
    eligible_when_avail = filter_menu_items(available_fish, profile)
    assert "che_07" not in {i["id"] for i in eligible_when_avail}
    reason = check_safety_conflict(fish_item, profile, check_availability=True)
    assert reason is not None
    assert "fish" in reason.lower()


@pytest.mark.asyncio
async def test_unknown_allergens_and_unknown_jain_vegan_fail_closed() -> None:
    """Unknown allergen, vegan, or jain data must be treated as unsafe."""
    mystery = {
        "id": "mys_1",
        "restaurant_id": "rest_tiffin",
        "name": "Chef Special",
        "price_paise": 10000,
        "veg": True,
        "diet": "veg",
        "vegan": None,
        "jain": None,
        "allergens": None,
        "available": True,
    }
    assert check_safety_conflict(mystery, TasteProfile(allergies=("fish",))) is not None
    assert check_safety_conflict(mystery, TasteProfile(diet="vegan")) is not None
    assert check_safety_conflict(mystery, TasteProfile(diet="jain")) is not None


@pytest.mark.asyncio
async def test_get_recommendations_explains_unknown_allergens() -> None:
    """When get_recommendations returns nothing due to unknown allergens, tool output says why."""

    class _UnknownAllergenProvider(MockFoodProvider):
        async def get_menu(self, restaurant_id: str) -> list[dict[str, Any]]:
            return [
                {
                    "id": "unk_1",
                    "restaurant_id": restaurant_id,
                    "name": "Mystery Curry",
                    "price_paise": 12000,
                    "veg": True,
                    "diet": "veg",
                    "allergens": None,
                    "available": True,
                }
            ]

    provider = _UnknownAllergenProvider(fixtures_only=True)
    profile = TasteProfile(diet="veg", allergies=("peanuts",))
    dispatcher = ToolDispatcher(provider, CheckoutState(user_id="u1", session_id="s1"), taste_profile=profile)

    out = await dispatcher.call("get_recommendations", {"restaurant_id": "rest_tiffin"})
    assert "unknown allergen" in out.lower()
    assert "unsafe" in out.lower()
