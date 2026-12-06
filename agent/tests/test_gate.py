"""Security tests for the confirmation gate and participant identity checks."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from agent import should_accept_data_message
from gate import CheckoutState, place_order
from tools import MockFoodProvider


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
async def test_place_order_respects_ordering_disabled_and_simulated_flow() -> None:
    """Verify disabled places nothing, simulated places one order, and reuse is rejected."""
    provider = MockFoodProvider(scenario="ok")
    await provider.add_to_cart("dosa-masala", 1)
    cart = await provider.get_cart()
    state = CheckoutState(user_id="alice", session_id="sess-1")
    token = state.issue_confirm_token(cart, now=100.0)

    disabled_res = await place_order(
        state,
        confirm_token=token,
        sender_identity="alice",
        idempotency_key="idem-1",
        provider=provider,
        ordering_mode="disabled",
        now=105.0,
    )
    assert disabled_res.status == "ordering_disabled"
    assert "disabled" in disabled_res.message.lower()
    assert len(provider._orders_by_key) == 0

    token = state.issue_confirm_token(cart, now=100.0)
    placed_res = await place_order(
        state,
        confirm_token=token,
        sender_identity="alice",
        idempotency_key="idem-1",
        provider=provider,
        ordering_mode="simulated",
        now=105.0,
    )
    assert placed_res.status == "placed"
    assert placed_res.order_ref is not None
    assert placed_res.total_paise == 17000
    assert len(provider._orders_by_key) == 1

    # Token reuse is rejected
    reuse_res = await place_order(
        state,
        confirm_token=token,
        sender_identity="alice",
        idempotency_key="idem-2",
        provider=provider,
        ordering_mode="simulated",
        now=106.0,
    )
    assert reuse_res.status == "rejected"
    assert len(provider._orders_by_key) == 1


@pytest.mark.asyncio
async def test_place_order_price_changed_before_place_re_reads_cart_and_asks_again() -> None:
    """Verify price_changed_before_place re-reads cart, issues a new token, and asks again."""
    provider = MockFoodProvider(scenario="price_changed_before_place")
    await provider.add_to_cart("dosa-masala", 1)
    cart = await provider.get_cart()
    state = CheckoutState(user_id="alice", session_id="sess-1")
    token = state.issue_confirm_token(cart, now=100.0)

    res = await place_order(
        state,
        confirm_token=token,
        sender_identity="alice",
        idempotency_key="idem-price-1",
        provider=provider,
        ordering_mode="simulated",
        now=105.0,
    )
    assert res.status == "cart_changed"
    assert res.updated_cart is not None
    assert res.updated_cart["total_paise"] == 18000
    assert res.new_confirm_token is not None
    assert state.awaiting_confirm is True
    assert len(provider._orders_by_key) == 0

    # Confirming with the new token places the order at the updated total
    res2 = await place_order(
        state,
        confirm_token=res.new_confirm_token.token,
        sender_identity="alice",
        idempotency_key="idem-price-2",
        provider=provider,
        ordering_mode="simulated",
        now=110.0,
    )
    assert res2.status == "placed"
    assert res2.total_paise == 18000


@pytest.mark.asyncio
async def test_place_order_timeout_and_rejected_leave_no_saved_order() -> None:
    """Verify place_timeout and place_rejected leave no saved order and report clear failure."""
    p_timeout = MockFoodProvider(scenario="place_timeout")
    await p_timeout.add_to_cart("dosa-masala", 1)
    state_t = CheckoutState(user_id="alice", session_id="sess-1")
    tok_t = state_t.issue_confirm_token(await p_timeout.get_cart(), now=100.0)

    res_t = await place_order(
        state_t,
        confirm_token=tok_t,
        sender_identity="alice",
        idempotency_key="idem-t",
        provider=p_timeout,
        ordering_mode="simulated",
        now=105.0,
    )
    assert res_t.status == "timeout"
    assert "timed out" in res_t.message.lower()
    assert len(p_timeout._orders_by_key) == 0

    p_rejected = MockFoodProvider(scenario="place_rejected")
    await p_rejected.add_to_cart("dosa-masala", 1)
    state_r = CheckoutState(user_id="alice", session_id="sess-1")
    tok_r = state_r.issue_confirm_token(await p_rejected.get_cart(), now=100.0)

    res_r = await place_order(
        state_r,
        confirm_token=tok_r,
        sender_identity="alice",
        idempotency_key="idem-r",
        provider=p_rejected,
        ordering_mode="simulated",
        now=105.0,
    )
    assert res_r.status == "failed"
    assert "rejected" in res_r.message.lower()
    assert len(p_rejected._orders_by_key) == 0
