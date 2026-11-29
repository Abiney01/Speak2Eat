"""Tests for rate limits, concurrent session caps, CORS, and fail-closed secrets."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app, validate_startup_settings
from app.security import rate_limiter, session_store
from app.settings import Settings, settings


def _reset_state() -> None:
    rate_limiter.reset()
    session_store.reset()


def test_client_supplied_user_id_is_ignored() -> None:
    """Verify POST /api/auth/session ignores body, query, and header user_id."""
    _reset_state()
    client = TestClient(app, base_url="http://localhost")
    resp = client.post(
        "/api/auth/session?user_id=attacker",
        json={"user_id": "attacker"},
        headers={"X-User-Id": "attacker"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["user_id"].startswith("user-")
    assert body["user_id"] != "attacker"


def test_per_ip_rate_limit_triggers_on_auth_and_livekit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify per-IP sliding-window limits return 429 with Retry-After on both endpoints."""
    _reset_state()
    monkeypatch.setattr(settings, "auth_ip_rate_limit", 2)
    monkeypatch.setattr(settings, "session_creation_hourly_limit_per_ip", 50)
    monkeypatch.setattr(settings, "livekit_ip_rate_limit", 2)
    monkeypatch.setattr(settings, "livekit_token_rate_limit", 50)

    client = TestClient(app, base_url="http://localhost")

    # 2 allowed on /api/auth/session, 3rd blocked
    assert client.post("/api/auth/session").status_code == 200
    assert client.post("/api/auth/session").status_code == 200
    blocked_auth = client.post("/api/auth/session")
    assert blocked_auth.status_code == 429
    assert "retry-after" in {k.lower() for k in blocked_auth.headers}

    # 2 allowed on /api/livekit/token, 3rd blocked
    assert client.post("/api/livekit/token").status_code == 200
    assert client.post("/api/livekit/token").status_code == 200
    blocked_lk = client.post("/api/livekit/token")
    assert blocked_lk.status_code == 429
    assert "retry-after" in {k.lower() for k in blocked_lk.headers}
    _reset_state()


def test_spoofed_xff_ignored_unless_trusted_proxy_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify X-Forwarded-For is ignored when TRUSTED_PROXY=False and honored when True."""
    _reset_state()
    monkeypatch.setattr(settings, "auth_ip_rate_limit", 1)
    monkeypatch.setattr(settings, "session_creation_hourly_limit_per_ip", 50)
    monkeypatch.setattr(settings, "trusted_proxy", False)

    client = TestClient(app, base_url="http://localhost")
    assert (
        client.post(
            "/api/auth/session",
            headers={"X-Forwarded-For": "198.51.100.1"},
        ).status_code
        == 200
    )
    # Different spoofed XFF still hits the same direct peer IP limit
    assert (
        client.post(
            "/api/auth/session",
            headers={"X-Forwarded-For": "198.51.100.2"},
        ).status_code
        == 429
    )

    _reset_state()
    monkeypatch.setattr(settings, "trusted_proxy", True)
    assert (
        client.post(
            "/api/auth/session",
            headers={"X-Forwarded-For": "198.51.100.1"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/auth/session",
            headers={"X-Forwarded-For": "198.51.100.2"},
        ).status_code
        == 200
    )
    _reset_state()


def test_session_creation_hourly_cap_triggers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify hourly per-IP session creation cap returns 429."""
    _reset_state()
    monkeypatch.setattr(settings, "auth_ip_rate_limit", 100)
    monkeypatch.setattr(settings, "session_creation_hourly_limit_per_ip", 2)

    client = TestClient(app, base_url="http://localhost")
    assert client.post("/api/auth/session").status_code == 200
    assert client.post("/api/auth/session").status_code == 200
    blocked = client.post("/api/auth/session")
    assert blocked.status_code == 429
    assert "retry-after" in {k.lower() for k in blocked.headers}
    _reset_state()


def test_global_concurrent_session_cap_returns_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify hitting MAX_CONCURRENT_SESSIONS returns 503 with a clear message."""
    _reset_state()
    monkeypatch.setattr(settings, "max_concurrent_sessions", 2)
    monkeypatch.setattr(settings, "livekit_token_rate_limit", 50)
    monkeypatch.setattr(settings, "livekit_ip_rate_limit", 50)

    client = TestClient(app, base_url="http://localhost")
    assert client.post("/api/auth/session").status_code == 200

    assert client.post("/api/livekit/token").status_code == 200
    assert client.post("/api/livekit/token").status_code == 200
    capped = client.post("/api/livekit/token")
    assert capped.status_code == 503
    assert "Maximum concurrent voice sessions reached" in capped.json()["detail"]
    _reset_state()


def test_cors_rejects_unlisted_origin_and_forbids_wildcard() -> None:
    """Verify wildcard CORS_ORIGINS fails validation and unlisted origins are rejected."""
    with pytest.raises(ValidationError):
        Settings(cors_origins=["*"])

    client = TestClient(app, base_url="http://localhost")
    allowed = client.options(
        "/api/livekit/token",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert allowed.headers.get("access-control-allow-origin") != "*"
    assert allowed.headers.get("access-control-allow-credentials") == "true"

    unlisted = client.options(
        "/api/livekit/token",
        headers={
            "Origin": "https://unlisted.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "access-control-allow-origin" not in unlisted.headers


def test_startup_fails_in_non_dev_without_session_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify non-dev startup fails closed when SESSION_SECRET is unset or too short."""
    with pytest.raises(ValidationError):
        Settings(app_env="production", session_secret="")
    with pytest.raises(ValidationError):
        Settings(app_env="staging", session_secret="short-secret")

    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "session_secret", "")
    with pytest.raises(RuntimeError):
        validate_startup_settings()


def test_cookie_secure_flag_when_not_localhost() -> None:
    """Verify session cookie sets Secure when not running on localhost."""
    _reset_state()
    client = TestClient(app, base_url="https://api.speak2eat.example")
    resp = client.post("/api/auth/session")
    assert resp.status_code == 200
    set_cookie = resp.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "secure" in set_cookie
    _reset_state()
