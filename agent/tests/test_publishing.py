"""Tests for LiveKit s2e.cart and s2e.status payload building and publishing."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

import agent as agent_module
from gate import CheckoutState, summary_hash
from prompts import SYSTEM_PROMPT
from publishing import (
    TOPIC_CANCEL,
    TOPIC_CART,
    TOPIC_CHECKOUT,
    TOPIC_CONFIRM,
    TOPIC_ORDER_RESULT,
    TOPIC_STATUS,
    RoomDataPublisher,
    build_cart_payload,
    build_status_payload,
)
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
    def __init__(self, name: str = "room-1") -> None:
        self.name = name
        self.local_participant = _FakeLocalParticipant()
        self._handlers: dict[str, list[Any]] = {}

    def on(self, event: str, cb: Any) -> None:
        self._handlers.setdefault(event, []).append(cb)


@pytest.mark.asyncio
async def test_build_cart_payload_from_provider_uses_integer_paise() -> None:
    provider = MockFoodProvider()
    await provider.add_to_cart("dosa-masala", 2)
    await provider.add_to_cart("coffee-filter", 1)
    cart = await provider.get_cart()

    payload = build_cart_payload(cart, version=1, last_heard_summary_hash=None)

    assert payload["version"] == 1
    assert payload["provider"] == "mock"
    assert payload["items"] == [
        {"id": "dosa-masala", "name": "Masala Dosa", "qty": 2, "price": 14000},
        {"id": "coffee-filter", "name": "Filter Coffee", "qty": 1, "price": 6000},
    ]
    assert payload["subtotal"] == 34000
    assert payload["fees"] == 3000
    assert payload["total"] == 37000
    assert payload["summary_hash"] == summary_hash(cart)
    assert payload["changed_since_heard"] is False

    for val in (payload["subtotal"], payload["fees"], payload["total"]):
        assert type(val) is int
    for item in payload["items"]:
        assert type(item["price"]) is int
        assert type(item["qty"]) is int


@pytest.mark.asyncio
async def test_publish_cart_increments_version_and_targets_user_only() -> None:
    room = _FakeRoom()
    publisher = RoomDataPublisher(room, target_identity="user-42")
    provider = MockFoodProvider()

    await provider.add_to_cart("paneer-tikka", 1)
    p1 = await publisher.publish_cart(await provider.get_cart(), last_heard_summary_hash=None)
    await provider.add_to_cart("naan-garlic", 2)
    p2 = await publisher.publish_cart(await provider.get_cart(), last_heard_summary_hash=None)

    assert p1 is not None and p1["version"] == 1
    assert p2 is not None and p2["version"] == 2
    assert len(room.local_participant.published) == 2

    for packet in room.local_participant.published:
        assert packet["topic"] == TOPIC_CART
        assert packet["reliable"] is True
        assert packet["destination_identities"] == ["user-42"]


@pytest.mark.asyncio
async def test_cart_payload_never_contains_model_written_text_and_tracks_changed_since_heard() -> None:
    room = _FakeRoom()
    publisher = RoomDataPublisher(room, target_identity="user-42")
    provider = MockFoodProvider()


    checkout_state = CheckoutState(user_id="user-42", session_id="sess-1")

    async def _on_cart_changed(cart: dict[str, Any], _hash: str) -> None:
        await publisher.publish_cart(
            cart,
            last_heard_summary_hash=checkout_state.last_heard_summary_hash,
        )

    agent = agent_module.Speak2EatAgent(
        instructions=SYSTEM_PROMPT,
        provider=provider,
        checkout_state=checkout_state,
        on_cart_changed=_on_cart_changed,
    )

    await agent.get_menu("rest-sagar")
    agent.reset_turn()
    await agent.add_to_cart("dosa-masala", 1)
    # Simulate arbitrary/hallucinated model text; it must never enter published cart payloads
    agent.verify_reply("Model hallucinated Pizza Margherita total rupees 999")
    await agent.request_checkout()
    await agent.add_to_cart("coffee-filter", 1)

    packets = [p for p in room.local_participant.published if p["topic"] == TOPIC_CART]
    assert [p["payload"]["version"] for p in packets] == [1, 2, 3]
    assert packets[0]["payload"]["changed_since_heard"] is False
    assert packets[1]["payload"]["changed_since_heard"] is False
    assert packets[2]["payload"]["changed_since_heard"] is True

    serialized_all = json.dumps(packets)
    assert "Pizza" not in serialized_all
    assert "hallucinated" not in serialized_all
    assert [i["name"] for i in packets[2]["payload"]["items"]] == [
        "Masala Dosa",
        "Filter Coffee",
    ]


@pytest.mark.asyncio
async def test_status_published_on_join_and_deduplicated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORDERING_MODE", "disabled")
    monkeypatch.setenv("APP_ENV", "dev")
    room = _FakeRoom()
    fake_ctx = SimpleNamespace(
        connect=AsyncMock(),
        room=room,
        job=SimpleNamespace(
            metadata=json.dumps({"user_id": "user-99", "session_id": "sess-9", "room": "room-1"})
        ),
    )

    session_handlers: dict[str, list] = {}
    fake_session = MagicMock()
    fake_session.on = MagicMock(
        side_effect=lambda event, cb: session_handlers.setdefault(event, []).append(cb)
    )
    async def _say_and_close(*_args: object, **_kwargs: object) -> None:
        for cb in session_handlers.get("close", ()):
            cb()

    fake_session.start = AsyncMock(side_effect=_say_and_close)
    fake_session.say = AsyncMock(side_effect=_say_and_close)

    monkeypatch.setattr(agent_module, "create_session", lambda _cfg: fake_session)
    monkeypatch.setattr(agent_module, "monitor_session_timeouts", AsyncMock())

    await agent_module.entrypoint(fake_ctx)

    status_packets = [p for p in room.local_participant.published if p["topic"] == TOPIC_STATUS]
    assert len(status_packets) >= 1
    assert status_packets[0]["reliable"] is True
    assert status_packets[0]["destination_identities"] == ["user-99"]
    assert status_packets[0]["payload"] == build_status_payload(
        ordering_mode="disabled",
        agent_state="initializing",
        scenario="ok",
    )

    # Deduplication check on RoomDataPublisher directly
    publisher = RoomDataPublisher(_FakeRoom(), target_identity="user-99")
    first = await publisher.publish_status(ordering_mode="disabled", agent_state="listening")
    duplicate = await publisher.publish_status(ordering_mode="disabled", agent_state="listening")
    changed = await publisher.publish_status(ordering_mode="disabled", agent_state="thinking")
    assert first == {"ordering_mode": "disabled", "agent_state": "listening"}
    assert duplicate is None
    assert changed == {"ordering_mode": "disabled", "agent_state": "thinking"}

    # Non-dev builds omit scenario from s2e.status
    from settings import get_agent_settings

    monkeypatch.setenv("APP_ENV", "production")
    get_agent_settings.cache_clear()
    prod_payload = build_status_payload(ordering_mode="simulated", agent_state="listening", scenario="ok")
    assert "scenario" not in prod_payload
    assert "practice_mode" not in prod_payload
    get_agent_settings.cache_clear()


def _make_packet(topic: str, payload: dict[str, Any], sender: str) -> SimpleNamespace:
    return SimpleNamespace(
        topic=topic,
        data=json.dumps(payload).encode("utf-8"),
        participant=SimpleNamespace(identity=sender),
    )


@pytest.mark.asyncio
async def test_checkout_confirm_and_cancel_gate_controls() -> None:
    room = _FakeRoom()
    publisher = RoomDataPublisher(room, target_identity="user-42")
    provider = MockFoodProvider()
    from data_handler import SessionPersistState

    checkout_state = CheckoutState(user_id="user-42", session_id="sess-1")

    async def _on_checkout(token_obj: Any, summary_text: str) -> None:
        await publisher.publish_checkout(token_obj, summary_text=summary_text)

    agent = agent_module.Speak2EatAgent(
        instructions=SYSTEM_PROMPT,
        provider=provider,
        checkout_state=checkout_state,
        on_checkout_requested=_on_checkout,
    )

    await agent.get_menu("rest-sagar")
    agent.reset_turn()
    await agent.add_to_cart("dosa-masala", 1)
    await agent.request_checkout()

    checkout_packets = [p for p in room.local_participant.published if p["topic"] == TOPIC_CHECKOUT]
    assert len(checkout_packets) == 1
    chk = checkout_packets[0]["payload"]
    assert chk["session_id"] == "sess-1"
    assert chk["summary_hash"] == summary_hash(await provider.get_cart())
    assert "Masala Dosa" in chk["summary_text"]
    token = chk["confirm_token"]

    persist_state = SessionPersistState()

    # 1. Confirm from another participant is ignored (does not consume token)
    res_other = await agent_module.handle_user_data_packet(
        _make_packet(TOPIC_CONFIRM, {"type": "confirm", "confirm_token": token, "session_id": "sess-1"}, "attacker"),
        provider=provider,
        checkout_state=checkout_state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="disabled",
    )
    assert res_other is None
    assert checkout_state.active_token is not None and checkout_state.active_token.used is False

    # 2. Valid confirm with ordering_enabled=False returns ordering_disabled and places nothing
    res_ok = await agent_module.handle_user_data_packet(
        _make_packet(TOPIC_CONFIRM, {"type": "confirm", "confirm_token": token, "session_id": "sess-1"}, "user-42"),
        provider=provider,
        checkout_state=checkout_state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="disabled",
    )
    assert res_ok == "ordering_disabled"
    assert room.local_participant.published[-1]["topic"] == TOPIC_ORDER_RESULT
    assert room.local_participant.published[-1]["payload"]["status"] == "ordering_disabled"

    # 3. Confirm reuse is rejected
    res_reuse = await agent_module.handle_user_data_packet(
        _make_packet(TOPIC_CONFIRM, {"type": "confirm", "confirm_token": token, "session_id": "sess-1"}, "user-42"),
        provider=provider,
        checkout_state=checkout_state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="disabled",
    )
    assert res_reuse == "rejected"

    # 4. Confirm after cart change is rejected
    await agent.request_checkout()
    token2 = checkout_state.active_token.token  # type: ignore[union-attr]
    await agent.add_to_cart("coffee-filter", 1)
    res_changed = await agent_module.handle_user_data_packet(
        _make_packet(TOPIC_CONFIRM, {"type": "confirm", "confirm_token": token2, "session_id": "sess-1"}, "user-42"),
        provider=provider,
        checkout_state=checkout_state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="disabled",
    )
    assert res_changed == "rejected"

    # 5. Expired confirm is rejected
    await agent.request_checkout()
    assert checkout_state.active_token is not None
    token3 = checkout_state.active_token.token
    checkout_state.active_token.expires_at = 0.0
    res_expired = await agent_module.handle_user_data_packet(
        _make_packet(TOPIC_CONFIRM, {"type": "confirm", "confirm_token": token3, "session_id": "sess-1"}, "user-42"),
        provider=provider,
        checkout_state=checkout_state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="disabled",
    )
    assert res_expired == "rejected"

    # 6. Cancel clears checkout state
    await agent.request_checkout()
    assert checkout_state.awaiting_confirm is True
    res_cancel = await agent_module.handle_user_data_packet(
        _make_packet(TOPIC_CANCEL, {"type": "cancel", "session_id": "sess-1"}, "user-42"),
        provider=provider,
        checkout_state=checkout_state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="disabled",
    )
    assert res_cancel == "cancelled"
    assert checkout_state.active_token is None
    assert checkout_state.awaiting_confirm is False
    assert checkout_state.last_heard_summary_hash is None


def test_agent_get_ordering_mode_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify agent get_ordering_mode defaults to disabled, accepts simulated, and fails closed."""
    from publishing import get_ordering_mode
    from settings import get_agent_settings

    for key in (
        "ORDERING_MODE",
        "APP_ENV",
        "SWIGGY_LIVE_ENABLED",
        "SWIGGY_OAUTH_CLIENT_ID",
        "SWIGGY_MCP_FOOD_URL",
    ):
        monkeypatch.delenv(key, raising=False)

    get_agent_settings.cache_clear()
    assert get_ordering_mode() == "disabled"

    monkeypatch.setenv("ORDERING_MODE", "simulated")
    get_agent_settings.cache_clear()
    assert get_ordering_mode() == "simulated"

    # Unrecognised / empty values fail closed to disabled
    for bad in ("yes", "", "   "):
        monkeypatch.setenv("ORDERING_MODE", bad)
        get_agent_settings.cache_clear()
        assert get_ordering_mode() == "disabled"

    # live guard requires production, live flag, client id, and non-local URL
    monkeypatch.setenv("ORDERING_MODE", "live")
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("SWIGGY_LIVE_ENABLED", "true")
    monkeypatch.setenv("SWIGGY_OAUTH_CLIENT_ID", "cid")
    monkeypatch.setenv("SWIGGY_MCP_FOOD_URL", "https://mcp.swiggy.com/food")
    get_agent_settings.cache_clear()
    assert get_ordering_mode() == "disabled"

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SWIGGY_MCP_FOOD_URL", "http://localhost:9000/mcp")
    get_agent_settings.cache_clear()
    assert get_ordering_mode() == "disabled"

    monkeypatch.setenv("SWIGGY_MCP_FOOD_URL", "https://mcp.swiggy.com/food")
    get_agent_settings.cache_clear()
    assert get_ordering_mode() == "live"
    get_agent_settings.cache_clear()


@pytest.mark.asyncio
async def test_publish_skips_disconnected_room_and_handles_publish_data_error() -> None:
    from livekit.rtc.participant import PublishDataError

    disconnected_room = _FakeRoom()
    disconnected_room.isconnected = lambda: False  # type: ignore[attr-defined]
    publisher = RoomDataPublisher(disconnected_room, target_identity="user-42")

    res = await publisher.publish_chat_reply(
        session_id="sess-1",
        in_reply_to="msg-1",
        text="hello",
        final=True,
    )
    assert res is None
    assert disconnected_room.local_participant.published == []

    closing_room = _FakeRoom()

    async def _raise_closed(*_args: Any, **_kwargs: Any) -> None:
        raise PublishDataError("failed to send data, room closed: channel closed")

    closing_room.local_participant.publish_data = _raise_closed  # type: ignore[method-assign]
    closing_publisher = RoomDataPublisher(closing_room, target_identity="user-42")

    res2 = await closing_publisher.publish_chat_reply(
        session_id="sess-1",
        in_reply_to="msg-2",
        text="hello",
        final=True,
    )
    assert res2 is None
