"""Unit tests for MockFoodProvider and its FoodProvider protocol conformance."""

from __future__ import annotations

import pytest

from gate import CheckoutState
from tools import FoodProvider, MockFoodProvider, ToolDispatcher


def test_mock_provider_has_two_restaurants_and_twelve_dishes() -> None:
    provider = MockFoodProvider()
    restaurants = provider.search_restaurants("", None)
    assert len(restaurants) == 2

    all_dishes = []
    for restaurant in restaurants:
        all_dishes.extend(provider.get_menu(restaurant["id"]))
    assert len(all_dishes) == 12
    assert all(isinstance(d["price"], int) and d["price"] > 0 for d in all_dishes)


def test_search_restaurants_filters_by_query_and_cuisine() -> None:
    provider = MockFoodProvider()

    south = provider.search_restaurants("dosa", None)
    assert [r["id"] for r in south] == ["rest-sagar"]

    north = provider.search_restaurants("tandoor", "North Indian")
    assert [r["id"] for r in north] == ["rest-punjab"]

    mismatch = provider.search_restaurants("dosa", "North Indian")
    assert mismatch == []


def test_get_menu_unknown_restaurant_returns_empty() -> None:
    provider = MockFoodProvider()
    assert provider.get_menu("nonexistent-rest") == []


def test_add_remove_set_cart_semantics() -> None:
    provider = MockFoodProvider()

    empty = provider.get_cart()
    assert empty["items"] == []
    assert empty["subtotal"] == 0
    assert empty["fees"] == 0
    assert empty["total"] == 0

    # null quantity becomes 1
    cart = provider.add_to_cart("dosa-masala", None)
    assert len(cart["items"]) == 1
    assert cart["items"][0]["quantity"] == 1
    assert cart["subtotal"] == 140
    assert cart["fees"] == 30
    assert cart["total"] == 170

    # add increments existing item
    cart = provider.add_to_cart("dosa-masala", 2)
    assert cart["items"][0]["quantity"] == 3
    assert cart["subtotal"] == 420
    assert cart["total"] == 450

    # set replaces quantity explicitly (and null becomes 1)
    cart = provider.set_cart_item_quantity("dosa-masala", 2)
    assert cart["items"][0]["quantity"] == 2
    assert cart["subtotal"] == 280

    cart = provider.set_cart_item_quantity("coffee-filter", None)
    assert {i["id"]: i["quantity"] for i in cart["items"]} == {
        "dosa-masala": 2,
        "coffee-filter": 1,
    }
    assert cart["subtotal"] == 340
    assert cart["total"] == 370

    # remove deletes item completely
    cart = provider.remove_from_cart("dosa-masala")
    assert [i["id"] for i in cart["items"]] == ["coffee-filter"]
    assert cart["subtotal"] == 60
    assert cart["total"] == 90

    cart = provider.remove_from_cart("coffee-filter")
    assert cart["items"] == []
    assert cart["fees"] == 0
    assert cart["total"] == 0


@pytest.mark.parametrize("bad_qty", [-1, -5, 0, 11])
def test_add_and_set_reject_invalid_quantities(bad_qty: int) -> None:
    provider = MockFoodProvider()
    with pytest.raises(ValueError):
        provider.add_to_cart("dosa-masala", bad_qty)
    with pytest.raises(ValueError):
        provider.set_cart_item_quantity("dosa-masala", bad_qty)


def test_add_and_set_reject_bool_and_unknown_item() -> None:
    provider = MockFoodProvider()
    with pytest.raises(TypeError):
        provider.add_to_cart("dosa-masala", True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        provider.add_to_cart("unknown-dish", 1)
    with pytest.raises(ValueError):
        provider.set_cart_item_quantity("unknown-dish", 1)


def test_tool_dispatcher_works_with_mock_food_provider() -> None:
    provider: FoodProvider = MockFoodProvider()
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state)

    res = dispatcher.call("search_restaurants", {"query": "biryani"})
    assert "Punjab Grill" in res

    cart_res = dispatcher.call("add_to_cart", {"item_id": "paneer-tikka", "quantity": None})
    assert "Paneer Tikka" in cart_res
    assert "290" in cart_res  # 260 + 30 delivery fee

    checkout_res = dispatcher.call("request_checkout", {})
    assert "290" in checkout_res
    assert state.awaiting_confirm is True
