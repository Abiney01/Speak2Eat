"""Tests for chat previous-order handling, checkout-only mode, and slot release."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest

from chat_handler import (
    ChatSessionController,
    _extract_assistant_text,
    _extract_tool_prices,
)
from data_handler import SessionPersistState, handle_user_data_packet
from gate import CheckoutState
from guard import check_domain_guard, verify_spoken_reply
from limits import AgentLimitsConfig, SessionLimitsController
from publishing import (
    TOPIC_CANCEL,
    TOPIC_CHAT,
    TOPIC_CONFIRM,
    TOPIC_MODE,
    TOPIC_REQUEST_CHECKOUT,
    TOPIC_SCENARIO,
    RoomDataPublisher,
)
from session import Speak2EatAgent
from tools import MockFoodProvider


class _FakeLocalParticipant:
    def __init__(self) -> None:
        self.published: list[dict[str, Any]] = []

    async def publish_data(
        self,
        payload: bytes | str,
        *,
        reliable: bool = True,
        destination_identities: list[str] | None = None,
        topic: str = "",
    ) -> None:
        self.published.append(
            {
                "payload": json.loads(payload if isinstance(payload, str) else payload.decode()),
                "reliable": reliable,
                "destination_identities": destination_identities or [],
                "topic": topic,
            }
        )


class _FakeRoom:
    def __init__(self) -> None:
        self.name = "room-fix-1"
        self.local_participant = _FakeLocalParticipant()
        self.disconnected = False

    async def disconnect(self) -> None:
        self.disconnected = True


class _FakeIO:
    def __init__(self) -> None:
        self.audio_enabled = True
        self.transcription_enabled = True

    def set_audio_enabled(self, enabled: bool) -> None:
        self.audio_enabled = enabled

    def set_transcription_enabled(self, enabled: bool) -> None:
        self.transcription_enabled = enabled


class _FakeHandle:
    def __init__(self, chat_items: list[Any]) -> None:
        self.chat_items = chat_items

    async def wait_for_playout(self) -> None:
        return None


class _FakeSession:
    def __init__(self, chat_items: list[Any]) -> None:
        self.input = _FakeIO()
        self.output = _FakeIO()
        self.chat_items = chat_items
        self.generate_calls = 0

    def generate_reply(self, *, user_input: str, input_modality: str = "text") -> _FakeHandle:
        self.generate_calls += 1
        return _FakeHandle(self.chat_items)

    def interrupt(self) -> None:
        return None


def _packet(topic: str, payload: dict[str, Any], identity: str = "user-1") -> SimpleNamespace:
    return SimpleNamespace(
        topic=topic,
        data=json.dumps(payload).encode("utf-8"),
        participant=SimpleNamespace(identity=identity),
    )


def test_fix1_extract_assistant_text_skips_empty_trailing_item() -> None:
    items = [
        SimpleNamespace(role="assistant", text_content="You ordered Masala dosa last time.", content=["You ordered Masala dosa last time."]),
        SimpleNamespace(role="assistant", text_content="", content=[]),
    ]
    assert _extract_assistant_text(items) == "You ordered Masala dosa last time."


def test_fix1_domain_guard_allows_history_and_preference_queries() -> None:
    for q in (
        "What was my previous order?",
        "Show my past orders",
        "Tell me my order history",
        "What are my allergies and preferences?",
    ):
        assert check_domain_guard(q) is None


def test_fix1_verify_spoken_reply_checks_tool_prices_for_history() -> None:
    empty_cart = {"items": [], "total_paise": 0}
    reply = "Your last order was Masala dosa for Rs 140."
    # Without matching tool price -> replaced with cart summary
    assert verify_spoken_reply(reply, empty_cart) != reply
    # With matching tool price -> allowed
    assert verify_spoken_reply(reply, empty_cart, allowed_prices=(140.0,)) == reply
    # With mismatched tool price -> replaced
    assert verify_spoken_reply(reply, empty_cart, allowed_prices=(120.0,)) != reply


@pytest.mark.asyncio
async def test_fix1_chat_mode_returns_previous_order_with_matching_tool_price() -> None:
    room = _FakeRoom()
    provider = MockFoodProvider()
    checkout_state = CheckoutState(user_id="user-1", session_id="sess-1")
    publisher = RoomDataPublisher(room, target_identity="user-1")
    agent = Speak2EatAgent(instructions="test", provider=provider, checkout_state=checkout_state)
    tool_output = SimpleNamespace(
        type="function_call_output",
        role="tool",
        output="Sagar Ratna (2026-12-20): Masala dosa x1 (price=140)",
    )
    msg = SimpleNamespace(
        role="assistant",
        text_content="Last time you ordered Masala dosa for Rs 140.",
        content=["Last time you ordered Masala dosa for Rs 140."],
    )
    empty_tail = SimpleNamespace(role="assistant", text_content="", content=[])
    assert _extract_tool_prices([tool_output, msg, empty_tail]) == frozenset({140.0})

    session = _FakeSession([tool_output, msg, empty_tail])
    limits = SessionLimitsController(AgentLimitsConfig.from_env(), user_id="user-1", session_id="sess-1", room=room.name)
    controller = ChatSessionController(
        session=session,
        agent=agent,
        checkout_state=checkout_state,
        publisher=publisher,
        limits=limits,
    )
    res = await controller.handle_chat(
        {"type": "chat", "session_id": "sess-1", "message_id": "m-1", "text": "What was my previous order?"}
    )
    assert res == "replied"
    published = room.local_participant.published[-1]["payload"]
    assert "Masala dosa" in published["text"]
    assert "140" in published["text"]


@pytest.mark.asyncio
async def test_fix2_checkout_only_rejects_chat_mode_scenario_and_makes_no_llm_calls() -> None:
    room = _FakeRoom()
    provider = MockFoodProvider(include_fixtures=False, scenario="ok")
    await provider.add_to_cart("dosa-masala", 1)
    checkout_state = CheckoutState(user_id="user-1", session_id="sess-1")
    publisher = RoomDataPublisher(room, target_identity="user-1")
    persist_state = SessionPersistState(checkout_only=True)
    session = _FakeSession([])
    limits = SessionLimitsController(AgentLimitsConfig.from_env(), user_id="user-1", session_id="sess-1", room=room.name)
    limits.ended = True
    controller = ChatSessionController(
        session=session,
        agent=Speak2EatAgent(instructions="test", provider=provider, checkout_state=checkout_state),
        checkout_state=checkout_state,
        publisher=publisher,
        limits=limits,
    )
    controller.checkout_only = True

    assert await handle_user_data_packet(
        _packet(TOPIC_CHAT, {"type": "chat", "session_id": "sess-1", "message_id": "m1", "text": "hi"}),
        provider=provider,
        checkout_state=checkout_state,
        publisher=publisher,
        persist_state=persist_state,
        chat_controller=controller,
    ) == "rejected:checkout_only"
    assert await handle_user_data_packet(
        _packet(TOPIC_MODE, {"type": "mode", "session_id": "sess-1", "mode": "voice"}),
        provider=provider,
        checkout_state=checkout_state,
        publisher=publisher,
        persist_state=persist_state,
        chat_controller=controller,
    ) == "rejected:checkout_only"
    assert await handle_user_data_packet(
        _packet(TOPIC_SCENARIO, {"scenario": "ok"}),
        provider=provider,
        checkout_state=checkout_state,
        publisher=publisher,
        persist_state=persist_state,
        chat_controller=controller,
    ) == "rejected:checkout_only"
    assert session.generate_calls == 0


@pytest.mark.asyncio
async def test_fix2_confirm_works_after_limits_ended_and_close_only_on_placed() -> None:
    room = _FakeRoom()
    provider = MockFoodProvider(include_fixtures=False, scenario="place_rejected")
    await provider.add_to_cart("dosa-masala", 1)
    checkout_state = CheckoutState(user_id="user-1", session_id="sess-1")
    publisher = RoomDataPublisher(room, target_identity="user-1")
    persist_state = SessionPersistState(checkout_only=True)
    closed_calls = 0

    def _on_done() -> None:
        nonlocal closed_calls
        closed_calls += 1

    # Request checkout
    res_req = await handle_user_data_packet(
        _packet(TOPIC_REQUEST_CHECKOUT, {"type": "request_checkout"}),
        provider=provider,
        checkout_state=checkout_state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="simulated",
        on_checkout_only_done=_on_done,
    )
    assert res_req == "checkout_requested"
    token = checkout_state.active_token
    assert token is not None

    # Rejected confirm must NOT trigger close so user can retry
    res_rej = await handle_user_data_packet(
        _packet(TOPIC_CONFIRM, {"type": "confirm", "confirm_token": token.token, "session_id": "sess-1"}),
        provider=provider,
        checkout_state=checkout_state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="simulated",
        on_checkout_only_done=_on_done,
    )
    assert res_rej in {"rejected", "failed"}
    assert closed_calls == 0

    # Retry with ok scenario succeeds and triggers close
    provider.set_scenario("ok")
    await handle_user_data_packet(
        _packet(TOPIC_REQUEST_CHECKOUT, {"type": "request_checkout"}),
        provider=provider,
        checkout_state=checkout_state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="simulated",
        on_checkout_only_done=_on_done,
    )
    token2 = checkout_state.active_token
    assert token2 is not None
    res_ok = await handle_user_data_packet(
        _packet(TOPIC_CONFIRM, {"type": "confirm", "confirm_token": token2.token, "session_id": "sess-1"}),
        provider=provider,
        checkout_state=checkout_state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="simulated",
        on_checkout_only_done=_on_done,
    )
    assert res_ok == "placed"
    assert closed_calls == 1


@pytest.mark.asyncio
async def test_fix2_timeout_during_confirm_defers_close_until_confirm_finishes() -> None:
    room = _FakeRoom()
    provider = MockFoodProvider(include_fixtures=False, scenario="ok")
    await provider.add_to_cart("dosa-masala", 1)
    checkout_state = CheckoutState(user_id="user-1", session_id="sess-1")
    publisher = RoomDataPublisher(room, target_identity="user-1")
    persist_state = SessionPersistState(checkout_only=True)
    events: list[str] = []

    class _SlowProvider(MockFoodProvider):
        async def place_order(self, cart: Any, idempotency_key: str) -> Any:
            await asyncio.sleep(0.05)
            events.append("placed")
            return await super().place_order(cart, idempotency_key)

    slow_provider = _SlowProvider(include_fixtures=False, scenario="ok")
    await slow_provider.add_to_cart("dosa-masala", 1)
    await handle_user_data_packet(
        _packet(TOPIC_REQUEST_CHECKOUT, {"type": "request_checkout"}),
        provider=slow_provider,
        checkout_state=checkout_state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="simulated",
    )
    token = checkout_state.active_token
    assert token is not None

    def _on_done() -> None:
        events.append("closed")

    async def _confirm_task() -> str | None:
        return await handle_user_data_packet(
            _packet(TOPIC_CONFIRM, {"type": "confirm", "confirm_token": token.token, "session_id": "sess-1"}),
            provider=slow_provider,
            checkout_state=checkout_state,
            publisher=publisher,
            persist_state=persist_state,
            ordering_mode="simulated",
            on_checkout_only_done=_on_done,
        )

    task = asyncio.create_task(_confirm_task())
    await asyncio.sleep(0.01)
    assert persist_state.placing_order is True
    # Simulate 5-minute timer expiring mid-confirm
    persist_state.checkout_only_expired = True
    assert "closed" not in events
    result = await task
    assert result == "placed"
    assert events == ["placed", "closed"]
    assert persist_state.placing_order is False


@pytest.mark.asyncio
async def test_fix2_cancel_works_in_checkout_only() -> None:
    room = _FakeRoom()
    provider = MockFoodProvider(include_fixtures=False, scenario="ok")
    await provider.add_to_cart("dosa-masala", 1)
    checkout_state = CheckoutState(user_id="user-1", session_id="sess-1")
    publisher = RoomDataPublisher(room, target_identity="user-1")
    persist_state = SessionPersistState(checkout_only=True)
    res = await handle_user_data_packet(
        _packet(TOPIC_CANCEL, {"type": "cancel", "session_id": "sess-1"}),
        provider=provider,
        checkout_state=checkout_state,
        publisher=publisher,
        persist_state=persist_state,
    )
    assert res == "cancelled"
