"""Dedicated tests for DisabledFoodProvider and provider factory guards.

DisabledFoodProvider is exempt from tests/provider_contract.py because in production
with ORDERING_MODE=disabled it must never expose a mock catalogue or allow cart/order
mutations; instead every user-facing operation fails closed with OrderingDisabledError.
"""

import json
from types import SimpleNamespace

import pytest

from data_handler import SessionPersistState, handle_user_data_packet
from env import provider_label_for
from gate import CheckoutState
from publishing import (
    TOPIC_CANCEL,
    TOPIC_CONFIRM,
    TOPIC_REQUEST_CHECKOUT,
    RoomDataPublisher,
)
from tools import (
    DisabledFoodProvider,
    FoodProvider,
    MockFoodProvider,
    OrderingDisabledError,
    ToolDispatcher,
    get_provider,
)


@pytest.mark.asyncio
async def test_disabled_provider_fails_closed_everywhere() -> None:
    """DisabledFoodProvider satisfies FoodProvider, returns empty cart, and raises on all actions."""
    provider = DisabledFoodProvider()
    assert provider.label == "disabled"
    for attr in (
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "remove_from_cart",
        "set_cart_item_quantity",
        "get_cart",
        "place_order",
    ):
        assert hasattr(provider, attr)
    assert isinstance(provider.label, str)
    # Protocol check
    _typed: FoodProvider = provider
    assert _typed.label == "disabled"

    cart = await provider.get_cart()
    assert cart["items"] == []
    assert cart["total_paise"] == 0

    with pytest.raises(OrderingDisabledError):
        await provider.search_restaurants("biryani", None)
    with pytest.raises(OrderingDisabledError):
        await provider.get_menu("rest-1")
    with pytest.raises(OrderingDisabledError):
        await provider.add_to_cart("item-1", 1)
    with pytest.raises(OrderingDisabledError):
        await provider.remove_from_cart("item-1")
    with pytest.raises(OrderingDisabledError):
        await provider.set_cart_item_quantity("item-1", 2)
    with pytest.raises(OrderingDisabledError):
        await provider.place_order(cart, "idem-1")


@pytest.mark.asyncio
async def test_dispatcher_and_data_handler_handle_ordering_disabled_error() -> None:
    """Dispatcher returns fixed spoken line and data_handler never crashes or leaks errors."""
    provider = DisabledFoodProvider()
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state)

    assert (
        await dispatcher.call("search_restaurants", {"query": "dosa"})
        == "Ordering isn't available right now."
    )
    assert (
        await dispatcher.call("get_menu", {"restaurant_id": "rest-1"})
        == "Ordering isn't available right now."
    )

    class _FakeRoom:
        class _Local:
            async def publish_data(self, *_args: object, **_kwargs: object) -> None:
                return None

        local_participant = _Local()

    publisher = RoomDataPublisher(_FakeRoom(), target_identity="user-1")
    for topic, payload in (
        (TOPIC_REQUEST_CHECKOUT, {"type": "request_checkout"}),
        (TOPIC_CANCEL, {"type": "cancel", "session_id": "sess-1"}),
        (TOPIC_CONFIRM, {"type": "confirm", "confirm_token": "tok", "session_id": "sess-1"}),
    ):
        pkt = SimpleNamespace(
            topic=topic,
            participant=SimpleNamespace(identity="user-1"),
            data=json.dumps(payload).encode("utf-8"),
        )
        await handle_user_data_packet(
            pkt,
            provider=provider,
            checkout_state=state,
            publisher=publisher,
            persist_state=SessionPersistState(),
            ordering_mode="disabled",
        )


def test_production_never_constructs_mock_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    """In production, MockFoodProvider.__init__ must never be called for any ordering mode."""

    def _forbid_mock(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("MockFoodProvider.__init__ must never be called in production")

    monkeypatch.setattr(MockFoodProvider, "__init__", _forbid_mock)

    prod_disabled = get_provider("SWIGGY", "disabled", None, is_dev=False)
    assert isinstance(prod_disabled, DisabledFoodProvider)

    with pytest.raises(ValueError, match="forbidden in production"):
        get_provider("SWIGGY", "simulated", None, is_dev=False)

    with pytest.raises(NotImplementedError):
        get_provider("SWIGGY", "live", None, is_dev=False)


def test_provider_factory_defensive_branches_and_label_parity() -> None:
    """Verify defensive ValueError branches and provider_label_for parity with factory."""
    with pytest.raises(ValueError, match="Unsupported ordering mode"):
        get_provider("SWIGGY", "bogus", None, is_dev=True)  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="forbidden in development"):
        get_provider("SWIGGY", "live", None, is_dev=True)

    assert get_provider("SWIGGY", "disabled", None, is_dev=True).label == provider_label_for(
        "development", "disabled"
    )
    assert get_provider("SWIGGY", "simulated", None, is_dev=True).label == provider_label_for(
        "development", "simulated"
    )
    assert get_provider("SWIGGY", "disabled", None, is_dev=False).label == provider_label_for(
        "production", "disabled"
    )
