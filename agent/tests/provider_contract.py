"""Parametrised contract test suite for FoodProvider implementations."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from tools import FoodProvider, MockFoodProvider, OrderResult


def _make_mock_provider() -> FoodProvider:
    return MockFoodProvider(scenario="ok")


PROVIDER_FACTORIES: dict[str, Callable[[], FoodProvider]] = {
    "mock": _make_mock_provider,
    # Future: "swiggy": lambda: SwiggyProvider(...),
}


@pytest.fixture(params=list(PROVIDER_FACTORIES.keys()))
def provider(request: pytest.FixtureRequest) -> FoodProvider:
    """Yield each registered FoodProvider implementation for contract verification."""
    factory = PROVIDER_FACTORIES[request.param]
    return factory()


@pytest.mark.asyncio
async def test_contract_search_and_menu(provider: FoodProvider) -> None:
    """Search returns restaurants and get_menu returns items with integer price_paise."""
    restaurants = await provider.search_restaurants("", None)
    assert isinstance(restaurants, list)
    assert len(restaurants) >= 1
    first = restaurants[0]
    for key in ("id", "name", "cuisine", "description"):
        assert key in first

    menu = await provider.get_menu(first["id"])
    assert isinstance(menu, list)
    assert len(menu) >= 1
    item = menu[0]
    assert isinstance(item["id"], str) and item["id"]
    assert isinstance(item["name"], str) and item["name"]
    assert type(item["price_paise"]) is int and item["price_paise"] > 0

    assert await provider.get_menu("unknown-restaurant-id") == []


@pytest.mark.asyncio
async def test_contract_cart_shape_and_add_remove_set_semantics(provider: FoodProvider) -> None:
    """Cart uses integer paise and enforces add/set/remove semantics."""
    empty = await provider.get_cart()
    assert isinstance(empty["restaurant_id"], str)
    assert isinstance(empty["restaurant_name"], str)
    assert empty["items"] == []
    assert empty["subtotal_paise"] == 0
    assert empty["fees_paise"] == 0
    assert empty["total_paise"] == 0

    restaurants = await provider.search_restaurants("", None)
    menu = await provider.get_menu(restaurants[0]["id"])
    item_id = menu[0]["id"]
    unit_price = menu[0]["price_paise"]

    # null quantity -> 1
    cart = await provider.add_to_cart(item_id, None)  # type: ignore[arg-type]
    assert cart["items"][0]["quantity"] == 1
    assert cart["items"][0]["price_paise"] == unit_price
    assert type(cart["subtotal_paise"]) is int
    assert type(cart["fees_paise"]) is int
    assert type(cart["total_paise"]) is int
    assert cart["total_paise"] == cart["subtotal_paise"] + cart["fees_paise"]

    # add increments
    cart = await provider.add_to_cart(item_id, 2)
    assert cart["items"][0]["quantity"] == 3
    assert cart["subtotal_paise"] == unit_price * 3

    # set replaces
    cart = await provider.set_cart_item_quantity(item_id, 2)
    assert cart["items"][0]["quantity"] == 2

    # set null -> 1
    cart = await provider.set_cart_item_quantity(item_id, None)  # type: ignore[arg-type]
    assert cart["items"][0]["quantity"] == 1

    # remove deletes completely
    cart = await provider.remove_from_cart(item_id)
    assert cart["items"] == []
    assert cart["total_paise"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_qty", [-1, -10, 0])
async def test_contract_rejects_non_positive_quantities(provider: FoodProvider, bad_qty: int) -> None:
    """Negative and zero quantities raise ValueError cleanly."""
    restaurants = await provider.search_restaurants("", None)
    menu = await provider.get_menu(restaurants[0]["id"])
    item_id = menu[0]["id"]

    with pytest.raises(ValueError):
        await provider.add_to_cart(item_id, bad_qty)
    with pytest.raises(ValueError):
        await provider.set_cart_item_quantity(item_id, bad_qty)


@pytest.mark.asyncio
async def test_contract_set_quantity_never_adds_new_item(provider: FoodProvider) -> None:
    """Setting quantity for an item not already in the cart raises ValueError and leaves cart empty."""
    restaurants = await provider.search_restaurants("", None)
    menu = await provider.get_menu(restaurants[0]["id"])
    item_id = menu[0]["id"]

    with pytest.raises(ValueError):
        await provider.set_cart_item_quantity(item_id, 2)

    cart = await provider.get_cart()
    assert cart["items"] == []


@pytest.mark.asyncio
async def test_contract_unknown_item_id_returns_clean_error(provider: FoodProvider) -> None:
    """Unknown item_id raises ValueError cleanly."""
    with pytest.raises(ValueError):
        await provider.add_to_cart("nonexistent-item-xyz", 1)
    with pytest.raises(ValueError):
        await provider.set_cart_item_quantity("nonexistent-item-xyz", 1)


@pytest.mark.asyncio
async def test_contract_place_order_idempotency(provider: FoodProvider) -> None:
    """Calling place_order twice with the same idempotency_key returns the same OrderResult."""
    restaurants = await provider.search_restaurants("", None)
    menu = await provider.get_menu(restaurants[0]["id"])
    cart = await provider.add_to_cart(menu[0]["id"], 1)

    res1 = await provider.place_order(cart, "contract-idem-1")
    res2 = await provider.place_order(cart, "contract-idem-1")

    assert isinstance(res1, OrderResult)
    assert res1 == res2
    assert res1.total_paise == cart["total_paise"]
    assert res1.provider_order_ref
    assert res1.placed_at


@pytest.mark.asyncio
async def test_contract_rejects_items_from_different_restaurant(provider: FoodProvider) -> None:
    """Adding an item from a different restaurant than the cart's raises ValueError cleanly."""
    restaurants = await provider.search_restaurants("", None)
    if len(restaurants) < 2:
        pytest.skip("Provider has fewer than 2 restaurants")
    menu_a = await provider.get_menu(restaurants[0]["id"])
    menu_b = await provider.get_menu(restaurants[1]["id"])
    await provider.add_to_cart(menu_a[0]["id"], 1)
    with pytest.raises(ValueError, match="different restaurant"):
        await provider.add_to_cart(menu_b[0]["id"], 1)
