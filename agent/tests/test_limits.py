"""Tests for agent session duration, idle timeout, turn-rate, budgets, and log redaction."""

import logging
from typing import Self

import pytest

from latency import RedactingFilter, redact_text
from limits import (
    CLOSING_LINE_DAILY_BUDGET,
    CLOSING_LINE_IDLE,
    CLOSING_LINE_MAX_DURATION,
    CLOSING_LINE_SESSION_BUDGET,
    CLOSING_LINE_TURN_RATE,
    AgentLimitsConfig,
    SessionLimitsController,
    is_daily_limit_429,
)


def test_max_session_duration_and_idle_timeout() -> None:
    """Verify max session length and idle timeout return pre-written closing lines."""
    now = [100.0]
    cfg = AgentLimitsConfig(
        max_session_duration_seconds=60,
        session_idle_timeout_seconds=15,
    )
    ctrl = SessionLimitsController(cfg, user_id="user-1", session_id="s1", now_fn=lambda: now[0])
    assert ctrl.check_timeouts() is None

    now[0] = 116.0
    assert ctrl.check_timeouts() == CLOSING_LINE_IDLE

    ctrl.touch_activity()
    assert ctrl.check_timeouts() is None

    now[0] = 161.0
    assert ctrl.check_timeouts() == CLOSING_LINE_MAX_DURATION


def test_turns_per_minute_and_history_trimming() -> None:
    """Verify turns-per-minute cap and history turn trimming."""
    now = [10.0]
    cfg = AgentLimitsConfig(max_turns_per_minute=2, max_history_turns=2)
    ctrl = SessionLimitsController(cfg, user_id="user-1", session_id="s1", now_fn=lambda: now[0])

    assert ctrl.record_turn() is None
    assert ctrl.record_turn() is None
    assert ctrl.record_turn() == CLOSING_LINE_TURN_RATE

    trimmed = ctrl.trim_history([1, 2, 3, 4, 5, 6])
    assert trimmed == [3, 4, 5, 6]


def test_session_budget_and_daily_limit_detection() -> None:
    """Verify per-session token budget and daily-limit 429 classification."""
    cfg = AgentLimitsConfig(max_session_tokens=100)
    ctrl = SessionLimitsController(cfg, user_id="user-1", session_id="s1")

    assert ctrl.record_llm_tokens(60) is None
    assert ctrl.record_llm_tokens(45) == CLOSING_LINE_SESSION_BUDGET

    assert is_daily_limit_429(RuntimeError("Error 429: insufficient_quota"))
    assert is_daily_limit_429(RuntimeError("429 Too Many Requests: tokens per day exceeded"))
    assert not is_daily_limit_429(RuntimeError("429 Rate limit reached: requests per min"))


@pytest.mark.asyncio
async def test_daily_budget_endpoint_exhausted(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify report_daily_tokens returns closing line when backend reports exhausted."""
    import httpx

    class _FakeResp:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {"used": 100000, "limit": 100000, "exhausted": True}

    class _FakeClient:
        def __init__(self, **_kwargs: object) -> None:
            pass

        async def __aenter__(self) -> Self:
            return self

        async def __aexit__(self, *_args: object) -> None:
            return None

        async def post(self, *_args: object, **_kwargs: object) -> _FakeResp:
            return _FakeResp()

    monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)
    ctrl = SessionLimitsController(
        AgentLimitsConfig(),
        user_id="user-1",
        session_id="s1",
    )
    assert await ctrl.report_daily_tokens(500) == CLOSING_LINE_DAILY_BUDGET


def test_agent_redacting_filter_masks_pii_and_secrets() -> None:
    """Verify agent RedactingFilter masks phone, email, password, and token."""
    raw = "user=bob@example.com phone=9876543210 password=mysecret token=gAAAAABn1234567890abcdef"
    masked = redact_text(raw)
    assert "bob@example.com" not in masked
    assert "9876543210" not in masked
    assert "mysecret" not in masked
    assert "gAAAAABn" not in masked

    record = logging.LogRecord("test", logging.INFO, "x.py", 1, "%s", (raw,), None)
    assert RedactingFilter().filter(record) is True
    assert "bob@example.com" not in record.getMessage()


@pytest.mark.asyncio
async def test_limits_reuses_shared_http_client_and_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    created: list["_TrackingClient"] = []

    class _FakeResp:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {"exhausted": False}

    class _TrackingClient:
        def __init__(self, **_kwargs: object) -> None:
            self.posts = 0
            self.closed = False
            created.append(self)

        async def post(self, *_args: object, **_kwargs: object) -> _FakeResp:
            self.posts += 1
            return _FakeResp()

        async def aclose(self) -> None:
            self.closed = True

    monkeypatch.setattr(httpx, "AsyncClient", _TrackingClient)
    ctrl = SessionLimitsController(AgentLimitsConfig(), user_id="u1", session_id="s1", room="r1")
    await ctrl.report_daily_tokens(10)
    await ctrl.report_daily_tokens(20)
    await ctrl.release_slot()
    assert len(created) == 1
    assert created[0].posts == 3
    await ctrl.aclose()
    assert created[0].closed is True
