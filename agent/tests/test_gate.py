"""Security tests for the confirmation gate and participant identity checks."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from agent import should_accept_data_message
from gate import CheckoutState, place_order


def test_confirm_from_another_participant_ignored() -> None:
    """Reject Confirm data messages from any participant other than the authenticated user."""
    cart = {"items": [{"name": "paneer tikka", "quantity": 1}], "total": 240}
    state = CheckoutState(user_id="alice", session_id="sess-1")
    token = state.issue_confirm_token(cart, now=100.0)

    assert not state.handle_confirm_data_message(
        {"type": "confirm", "confirm_token": token, "session_id": "sess-1"},
        sender_identity="bob",
        cart=cart,
        now=105.0,
    )
    assert not state.handle_confirm_data_message(
        {"type": "confirm", "confirm_token": token, "session_id": "sess-1"},
        sender_identity=None,
        cart=cart,
        now=105.0,
    )
    assert should_accept_data_message("bob", "alice") is False
    assert should_accept_data_message("alice", "alice") is True


def test_confirm_after_cart_change_rejected() -> None:
    """Invalidate and reject confirm token if the cart changed after summary."""
    cart_v1 = {"items": [{"name": "paneer tikka", "quantity": 1}], "total": 240}
    cart_v2 = {"items": [{"name": "paneer tikka", "quantity": 2}], "total": 480}
    state = CheckoutState(user_id="alice", session_id="sess-1")
    token = state.issue_confirm_token(cart_v1, now=100.0)

    assert state.invalidate_on_cart_change(cart_v2) is True
    assert not state.handle_confirm_data_message(
        {"type": "confirm", "confirm_token": token, "session_id": "sess-1"},
        sender_identity="alice",
        cart=cart_v2,
        now=105.0,
    )


def test_confirm_reuse_rejected() -> None:
    """Confirm tokens are single-use and cannot be replayed."""
    cart = {"items": [{"name": "butter naan", "quantity": 2}], "total": 120}
    state = CheckoutState(user_id="alice", session_id="sess-1")
    token = state.issue_confirm_token(cart, now=100.0)

    first = state.handle_confirm_data_message(
        {"type": "confirm", "confirm_token": token, "session_id": "sess-1"},
        sender_identity="alice",
        cart=cart,
        now=105.0,
    )
    second = state.handle_confirm_data_message(
        {"type": "confirm", "confirm_token": token, "session_id": "sess-1"},
        sender_identity="alice",
        cart=cart,
        now=106.0,
    )
    assert first is True
    assert second is False


def test_expired_confirm_token_rejected() -> None:
    """Confirm tokens expire after their short TTL."""
    cart = {"items": [{"name": "masala dosa", "quantity": 1}], "total": 150}
    state = CheckoutState(user_id="alice", session_id="sess-1")
    token = state.issue_confirm_token(cart, ttl_seconds=30.0, now=100.0)

    assert not state.handle_confirm_data_message(
        {"type": "confirm", "confirm_token": token, "session_id": "sess-1"},
        sender_identity="alice",
        cart=cart,
        now=131.0,
    )


@pytest.mark.asyncio
async def test_place_order_respects_ordering_disabled_and_idempotency_key() -> None:
    """Verify place_order blocks when ordering_enabled=False and passes idempotency_key when stubbed."""
    cart = {"items": [{"name": "chicken 65", "quantity": 1}], "total": 280}
    state = CheckoutState(user_id="alice", session_id="sess-1")
    token = state.issue_confirm_token(cart, now=100.0)

    swiggy_stub = MagicMock()
    swiggy_stub.get_cart = AsyncMock(return_value=cart)
    swiggy_stub.place_order = AsyncMock(return_value="ORDER-STUB-1")

    disabled_msg = await place_order(
        state,
        confirm_token=token,
        sender_identity="alice",
        idempotency_key="idem-1",
        swiggy_client=swiggy_stub,
        ordering_enabled=False,
        now=105.0,
    )
    assert disabled_msg == "Ordering is disabled in this environment."
    swiggy_stub.place_order.assert_not_called()

    enabled_msg = await place_order(
        state,
        confirm_token=token,
        sender_identity="alice",
        idempotency_key="idem-1",
        swiggy_client=swiggy_stub,
        ordering_enabled=True,
        now=105.0,
    )
    assert enabled_msg == "ORDER-STUB-1"
    swiggy_stub.place_order.assert_awaited_once_with(cart, idempotency_key="idem-1")
