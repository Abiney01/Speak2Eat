"""Hermetic tests for Sub-step 4 agent order persistence, retries, speech, and guards."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = str(REPO_ROOT / "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import backend_client
import data_handler
from env import reset_env_warnings
from gate import CheckoutState, GatePlaceOrderResult
from publishing import TOPIC_CONFIRM, TOPIC_ORDER_RESULT, RoomDataPublisher
from settings import get_agent_settings
from tools import DisabledFoodProvider, OrderingDisabledError
from tools.mock_provider import MockFoodProvider

SECRET = "agent-persist-test-secret-0123456789"


def _make_room() -> SimpleNamespace:
    class _FakeLocalParticipant:
        def __init__(self) -> None:
            self.published: list[dict[str, Any]] = []

        async def publish_data(
            self,
            payload: bytes | str,
            reliable: bool = True,
            topic: str = "",
            destination_identities: list[str] | None = None,
        ) -> None:
            raw = payload.decode("utf-8") if isinstance(payload, (bytes, bytearray)) else payload
            self.published.append({"topic": topic, "payload": json.loads(raw)})

    return SimpleNamespace(local_participant=_FakeLocalParticipant())


def _make_confirm_packet(token: str, session_id: str = "sess-1", identity: str = "42") -> SimpleNamespace:
    return SimpleNamespace(
        participant=SimpleNamespace(identity=identity),
        topic=TOPIC_CONFIRM,
        data=json.dumps(
            {"type": "confirm", "confirm_token": token, "session_id": session_id}
        ).encode("utf-8"),
    )


def _sample_gate_result(
    *,
    order_ref: str = "sim-ref-1",
    placed_at: Any = "2026-12-06T12:00:00+00:00",
    total_paise: int = 31000,
    fees_paise: int = 3000,
) -> GatePlaceOrderResult:
    return GatePlaceOrderResult(
        status="placed",
        message=f"Practice order placed ({order_ref}).",
        order_ref=order_ref,
        total_paise=total_paise,
        placed_at=placed_at,
        placed_cart={
            "provider": "SWIGGY",
            "restaurant_id": "rest-punjab",
            "restaurant_name": "Punjab Grill",
            "items": [
                {
                    "id": "butter-chicken",
                    "name": "Butter Chicken",
                    "quantity": 1,
                    "price_paise": 28000,
                }
            ],
            "subtotal_paise": 28000,
            "fees_paise": fees_paise,
            "total_paise": total_paise,
        },
    )


@pytest.mark.asyncio
async def test_persist_payload_from_real_builder_and_mock_transport_validates_against_backend_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real builder + httpx.MockTransport JSON body matches backend InternalCreateOrderRequest shape."""
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("AGENT_INTERNAL_SECRET", SECRET)
    get_agent_settings.cache_clear()

    received_bodies: list[dict[str, Any]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-Agent-Secret"] == SECRET
        body = json.loads(request.content.decode("utf-8"))
        received_bodies.append(body)
        assert set(body.keys()) == {
            "user_id",
            "provider",
            "provider_order_ref",
            "idempotency_key",
            "status",
            "total_paise",
            "fees_paise",
            "restaurant_id",
            "restaurant_name",
            "placed_at",
            "items",
        }
        assert datetime.fromisoformat(body["placed_at"]).tzinfo is not None
        return httpx.Response(201, json={"id": 1})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        # Also test datetime placed_at serialization through MockTransport
        gr = _sample_gate_result(placed_at=datetime(2026, 12, 6, 12, 0, tzinfo=UTC))
        ok = await backend_client._persist_placed_order(
            user_id="42",
            ordering_mode="simulated",
            idempotency_key="idem-real-1",
            gate_result=gr,
            http_client=client,
        )
        assert ok is True
        assert len(received_bodies) == 1
        assert received_bodies[0]["fees_paise"] == 3000
        assert received_bodies[0]["status"] == "SIMULATED"

    # Naive placed_at or local sum mismatch rejected locally without HTTP
    assert (
        backend_client.build_order_persist_payload(
            user_id=42,
            idempotency_key="k",
            gate_result=_sample_gate_result(placed_at=datetime(2026, 12, 6, 12, 0)),
        )
        is None
    )
    assert (
        backend_client.build_order_persist_payload(
            user_id=42,
            idempotency_key="k",
            gate_result=_sample_gate_result(total_paise=99999),
        )
        is None
    )


@pytest.mark.asyncio
async def test_persist_status_codes_retries_and_retry_after_table(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """200/201 succeed; 409/422/401/403 do not retry; 503 with Retry-After and timeout retry once."""
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("AGENT_INTERNAL_SECRET", SECRET)
    get_agent_settings.cache_clear()

    async def _noop_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(backend_client.asyncio, "sleep", _noop_sleep)

    # _parse_retry_after table
    assert backend_client._parse_retry_after(None) == 0.25
    assert backend_client._parse_retry_after("-5") == 0.25
    assert backend_client._parse_retry_after("nan") == 0.25
    assert backend_client._parse_retry_after("inf") == 0.25
    assert backend_client._parse_retry_after("99") == backend_client.MAX_RETRY_AFTER_SECONDS
    future_http_date = format_datetime(datetime.now(UTC) + timedelta(seconds=30), usegmt=True)
    assert backend_client._parse_retry_after(future_http_date) == backend_client.MAX_RETRY_AFTER_SECONDS

    for ok_code in (200, 201):
        calls = 0

        def _ok_handler(_req: httpx.Request, code: int = ok_code) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(code, json={"id": 1})

        async with httpx.AsyncClient(transport=httpx.MockTransport(_ok_handler)) as client:
            assert (
                await backend_client._persist_placed_order(
                    user_id="42",
                    ordering_mode="simulated",
                    idempotency_key=f"k-{ok_code}",
                    gate_result=_sample_gate_result(),
                    http_client=client,
                )
                is True
            )
            assert calls == 1

    for fail_code in (409, 422, 401, 403):
        calls = 0

        def _no_retry_handler(_req: httpx.Request, code: int = fail_code) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(code, json={"detail": "err"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(_no_retry_handler)) as client:
            assert (
                await backend_client._persist_placed_order(
                    user_id="42",
                    ordering_mode="simulated",
                    idempotency_key=f"k-{fail_code}",
                    gate_result=_sample_gate_result(),
                    http_client=client,
                )
                is False
            )
            assert calls == 1

    # 503 with Retry-After retries once -> 201
    calls_503 = 0

    def _retry_503(_req: httpx.Request) -> httpx.Response:
        nonlocal calls_503
        calls_503 += 1
        if calls_503 == 1:
            return httpx.Response(503, headers={"Retry-After": "1"})
        return httpx.Response(201, json={"id": 1})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_retry_503)) as client:
        assert (
            await backend_client._persist_placed_order(
                user_id="42",
                ordering_mode="simulated",
                idempotency_key="k-503",
                gate_result=_sample_gate_result(),
                http_client=client,
            )
            is True
        )
        assert calls_503 == 2

    # Timeout retries once -> 200
    calls_timeout = 0

    def _retry_timeout(req: httpx.Request) -> httpx.Response:
        nonlocal calls_timeout
        calls_timeout += 1
        if calls_timeout == 1:
            raise httpx.ReadTimeout("timed out", request=req)
        return httpx.Response(200, json={"id": 1})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_retry_timeout)) as client:
        assert (
            await backend_client._persist_placed_order(
                user_id="42",
                ordering_mode="simulated",
                idempotency_key="k-to",
                gate_result=_sample_gate_result(),
                http_client=client,
            )
            is True
        )
        assert calls_timeout == 2


@pytest.mark.asyncio
async def test_persist_failure_publishes_fixed_line_and_speaks_without_blocking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unexpected RuntimeError still publishes s2e.order_result(history_saved=False) and speaks fixed line."""
    room = _make_room()
    provider = MockFoodProvider(provider_name="SWIGGY", scenario="ok")
    await provider.add_to_cart("butter-chicken", 1)
    cart = await provider.get_cart()
    state = CheckoutState(user_id="42", session_id="sess-1")
    token = state.issue_confirm_token(cart)
    publisher = RoomDataPublisher(room, target_identity="42")
    persist_state = data_handler.SessionPersistState()

    async def _boom(**_kwargs: Any) -> bool:
        raise RuntimeError("boom")

    monkeypatch.setattr(data_handler, "_persist_placed_order", _boom)

    spoken: list[str] = []
    status = await data_handler.handle_user_data_packet(
        _make_confirm_packet(token),
        provider=provider,
        checkout_state=state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="simulated",
        speak_fn=lambda text: spoken.append(text),
    )
    assert status == "placed"
    assert spoken == [backend_client.ORDER_PERSIST_FAILED_SPEECH]
    order_pubs = [p for p in room.local_participant.published if p["topic"] == TOPIC_ORDER_RESULT]
    assert len(order_pubs) == 1
    pub = order_pubs[-1]
    assert pub["topic"] == TOPIC_ORDER_RESULT
    assert pub["payload"]["status"] == "placed"
    assert pub["payload"]["history_saved"] is False
    assert "history" not in pub["payload"]["message"].lower()

    # Success path says nothing about history
    async def _ok(**_kwargs: Any) -> bool:
        return True

    monkeypatch.setattr(data_handler, "_persist_placed_order", _ok)
    await provider.add_to_cart("butter-chicken", 1)
    cart2 = await provider.get_cart()
    token2 = state.issue_confirm_token(cart2)
    spoken2: list[str] = []
    await data_handler.handle_user_data_packet(
        _make_confirm_packet(token2),
        provider=provider,
        checkout_state=state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="simulated",
        speak_fn=lambda text: spoken2.append(text),
    )
    assert spoken2 == []
    order_pubs2 = [p for p in room.local_participant.published if p["topic"] == TOPIC_ORDER_RESULT]
    assert len(order_pubs2) == 2
    assert order_pubs2[-1]["payload"]["history_saved"] is True
    assert "history" not in order_pubs2[-1]["payload"]["message"].lower()


@pytest.mark.asyncio
async def test_concurrent_confirms_and_post_failure_confirm_stopped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two concurrent confirms via asyncio.gather -> 1 place_order + 1 HTTP call; post-failure confirm rejected."""
    room = _make_room()
    provider = MockFoodProvider(provider_name="SWIGGY", scenario="ok")
    await provider.add_to_cart("butter-chicken", 1)
    cart = await provider.get_cart()
    state = CheckoutState(user_id="42", session_id="sess-1")
    token = state.issue_confirm_token(cart)
    publisher = RoomDataPublisher(room, target_identity="42")
    persist_state = data_handler.SessionPersistState()

    place_calls = 0
    orig_place = provider.place_order

    async def _counting_place(c: Any, idempotency_key: str) -> Any:
        nonlocal place_calls
        place_calls += 1
        return await orig_place(c, idempotency_key=idempotency_key)

    monkeypatch.setattr(provider, "place_order", _counting_place)

    http_calls = 0

    async def _slow_persist(**_kwargs: Any) -> bool:
        nonlocal http_calls
        http_calls += 1
        await asyncio.sleep(0.05)
        return True

    monkeypatch.setattr(data_handler, "_persist_placed_order", _slow_persist)

    pkt = _make_confirm_packet(token)
    r1, r2 = await asyncio.gather(
        data_handler.handle_user_data_packet(
            pkt,
            provider=provider,
            checkout_state=state,
            publisher=publisher,
            persist_state=persist_state,
            ordering_mode="simulated",
        ),
        data_handler.handle_user_data_packet(
            pkt,
            provider=provider,
            checkout_state=state,
            publisher=publisher,
            persist_state=persist_state,
            ordering_mode="simulated",
        ),
    )
    assert sorted([str(r1), str(r2)]) == ["placed", "rejected"]
    assert place_calls == 1
    assert http_calls == 1

    # After a failed persist, a later confirm with the same token is stopped by the single-use token
    await provider.add_to_cart("butter-chicken", 1)
    token_fail = state.issue_confirm_token(await provider.get_cart())

    async def _fail_persist(**_kwargs: Any) -> bool:
        return False

    monkeypatch.setattr(data_handler, "_persist_placed_order", _fail_persist)
    pkt_fail = _make_confirm_packet(token_fail)
    assert (
        await data_handler.handle_user_data_packet(
            pkt_fail,
            provider=provider,
            checkout_state=state,
            publisher=publisher,
            persist_state=persist_state,
            ordering_mode="simulated",
        )
        == "placed"
    )
    assert (
        await data_handler.handle_user_data_packet(
            pkt_fail,
            provider=provider,
            checkout_state=state,
            publisher=publisher,
            persist_state=persist_state,
            ordering_mode="simulated",
        )
        == "rejected"
    )
    assert place_calls == 2


@pytest.mark.asyncio
async def test_wrong_empty_secret_and_non_ascii_user_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Wrong secret and empty secret give the fixed line; non-ASCII digits rejected."""
    reset_env_warnings()
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("AGENT_INTERNAL_SECRET", "")
    get_agent_settings.cache_clear()

    # Empty secret skips HTTP and returns False
    assert (
        await backend_client._persist_placed_order(
            user_id="42",
            ordering_mode="simulated",
            idempotency_key="k-empty",
            gate_result=_sample_gate_result(),
        )
        is False
    )

    # Non-ASCII digits rejected
    monkeypatch.setenv("AGENT_INTERNAL_SECRET", SECRET)
    get_agent_settings.cache_clear()
    assert (
        await backend_client._persist_placed_order(
            user_id="१२३",
            ordering_mode="simulated",
            idempotency_key="k-unicode",
            gate_result=_sample_gate_result(),
        )
        is False
    )

    # Wrong secret (401) -> fixed line spoken and published
    def _unauth(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"detail": "Invalid"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_unauth)) as client:
        monkeypatch.setattr(backend_client, "get_shared_http_client", lambda: client)
        room = _make_room()
        provider = MockFoodProvider(provider_name="SWIGGY", scenario="ok")
        await provider.add_to_cart("butter-chicken", 1)
        state = CheckoutState(user_id="42", session_id="sess-1")
        token = state.issue_confirm_token(await provider.get_cart())
        spoken: list[str] = []
        await data_handler.handle_user_data_packet(
            _make_confirm_packet(token),
            provider=provider,
            checkout_state=state,
            publisher=RoomDataPublisher(room, target_identity="42"),
            persist_state=data_handler.SessionPersistState(),
            ordering_mode="simulated",
            speak_fn=lambda text: spoken.append(text),
        )
        assert spoken == [backend_client.ORDER_PERSIST_FAILED_SPEECH]
        order_pubs = [p for p in room.local_participant.published if p["topic"] == TOPIC_ORDER_RESULT]
        assert len(order_pubs) == 1
        assert order_pubs[-1]["payload"]["history_saved"] is False


@pytest.mark.asyncio
async def test_disabled_provider_and_scenarios_never_persist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DisabledFoodProvider, non-simulated mode, and non-placed scenarios never call persist."""
    persist_calls = 0

    async def _spy_persist(**_kwargs: Any) -> bool:
        nonlocal persist_calls
        persist_calls += 1
        return True

    monkeypatch.setattr(data_handler, "_persist_placed_order", _spy_persist)

    # DisabledFoodProvider cannot produce an OrderResult
    disabled = DisabledFoodProvider()
    with pytest.raises(OrderingDisabledError):
        await disabled.place_order(await disabled.get_cart(), idempotency_key="k")

    room = _make_room()
    state = CheckoutState(user_id="42", session_id="sess-1")
    token = state.issue_confirm_token(await disabled.get_cart())
    await data_handler.handle_user_data_packet(
        _make_confirm_packet(token),
        provider=disabled,
        checkout_state=state,
        publisher=RoomDataPublisher(room, target_identity="42"),
        persist_state=data_handler.SessionPersistState(),
        ordering_mode="disabled",
    )
    assert persist_calls == 0

    # Non-placed scenarios never persist
    for scen in ("price_changed_before_place", "item_unavailable", "place_timeout", "place_rejected"):
        prov = MockFoodProvider(provider_name="SWIGGY", scenario=scen)
        await prov.add_to_cart("butter-chicken", 1)
        st = CheckoutState(user_id="42", session_id="sess-1")
        tok = st.issue_confirm_token(await prov.get_cart())
        res = await data_handler.handle_user_data_packet(
            _make_confirm_packet(tok),
            provider=prov,
            checkout_state=st,
            publisher=RoomDataPublisher(_make_room(), target_identity="42"),
            persist_state=data_handler.SessionPersistState(),
            ordering_mode="simulated",
        )
        assert res != "placed"
    assert persist_calls == 0


@pytest.mark.asyncio
async def test_caplog_excludes_secret_item_name_and_user_name(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Failing persist logs order_ref and status only; never header secret, item name, or user name."""
    secret_val = "caplog-agent-persist-secret-0123456789"
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("AGENT_INTERNAL_SECRET", secret_val)
    get_agent_settings.cache_clear()

    def _err(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"detail": "db down"})

    async def _noop_sleep(_d: float) -> None:
        return None

    monkeypatch.setattr(backend_client.asyncio, "sleep", _noop_sleep)
    caplog.set_level("DEBUG")
    gr = _sample_gate_result(order_ref="sim-caplog-ref")
    gr.placed_cart["items"][0]["name"] = "SecretDishNameXYZ"  # type: ignore[index]

    async with httpx.AsyncClient(transport=httpx.MockTransport(_err)) as client:
        ok = await backend_client._persist_placed_order(
            user_id="42",
            ordering_mode="simulated",
            idempotency_key="k-caplog",
            gate_result=gr,
            http_client=client,
        )
        assert ok is False

    assert secret_val not in caplog.text
    assert "SecretDishNameXYZ" not in caplog.text
    assert "Abiney" not in caplog.text
    assert "sim-caplog-ref" in caplog.text


@pytest.mark.asyncio
async def test_persist_failure_adds_fixed_line_to_next_model_turn_chat_ctx(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify agent.py's speak_fn(add_to_chat_ctx=True) puts the fixed failure line in chat_ctx."""
    chat_ctx: list[str] = []

    class _FakeSession:
        def say(self, text: str, *, add_to_chat_ctx: bool = False) -> None:
            if add_to_chat_ctx:
                chat_ctx.append(text)

    fake_session = _FakeSession()
    room = _make_room()
    provider = MockFoodProvider(provider_name="SWIGGY", scenario="ok")
    await provider.add_to_cart("butter-chicken", 1)
    state = CheckoutState(user_id="42", session_id="sess-1")
    token = state.issue_confirm_token(await provider.get_cart())

    async def _fail(**_kwargs: Any) -> bool:
        return False

    monkeypatch.setattr(data_handler, "_persist_placed_order", _fail)
    await data_handler.handle_user_data_packet(
        _make_confirm_packet(token),
        provider=provider,
        checkout_state=state,
        publisher=RoomDataPublisher(room, target_identity="42"),
        persist_state=data_handler.SessionPersistState(),
        ordering_mode="simulated",
        speak_fn=lambda text: fake_session.say(text, add_to_chat_ctx=True),
    )
    assert chat_ctx == [backend_client.ORDER_PERSIST_FAILED_SPEECH]
