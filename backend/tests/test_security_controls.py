"""Tests for auth, CSRF, rate limits, concurrent session caps, CORS, and security headers."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.auth import SESSION_COOKIE_NAME
from app.main import app, validate_startup_settings
from app.security import rate_limiter, session_store
from app.settings import Settings, settings

CSRF_HEADERS = {"X-Requested-With": "Speak2Eat"}


def _register_and_login(client: TestClient, email: str = "user@example.com") -> None:
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "password": "correct-horse-battery"},
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 200


def test_per_ip_rate_limit_triggers_on_login_and_livekit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify per-IP sliding-window limits return 429 with Retry-After."""
    monkeypatch.setattr(settings, "login_ip_rate_limit", 2)
    monkeypatch.setattr(settings, "login_email_rate_limit", 50)
    monkeypatch.setattr(settings, "livekit_ip_rate_limit", 2)
    monkeypatch.setattr(settings, "livekit_token_rate_limit", 50)

    client = TestClient(app, base_url="http://localhost")
    _register_and_login(client, "ip-test@example.com")

    assert (
        client.post(
            "/api/auth/login",
            json={"email": "ip-test@example.com", "password": "wrong-password-1"},
            headers=CSRF_HEADERS,
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "ip-test@example.com", "password": "wrong-password-2"},
            headers=CSRF_HEADERS,
        ).status_code
        == 401
    )
    blocked_login = client.post(
        "/api/auth/login",
        json={"email": "ip-test@example.com", "password": "wrong-password-3"},
        headers=CSRF_HEADERS,
    )
    assert blocked_login.status_code == 429
    assert "retry-after" in {k.lower() for k in blocked_login.headers}

    assert client.post("/api/livekit/token", json={}, headers=CSRF_HEADERS).status_code == 200
    assert client.post("/api/livekit/token", json={}, headers=CSRF_HEADERS).status_code == 200
    blocked_lk = client.post("/api/livekit/token", json={}, headers=CSRF_HEADERS)
    assert blocked_lk.status_code == 429
    assert "retry-after" in {k.lower() for k in blocked_lk.headers}


def test_spoofed_xff_ignored_unless_trusted_proxy_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify X-Forwarded-For is ignored when TRUSTED_PROXY=False and honored when True."""
    monkeypatch.setattr(settings, "register_ip_rate_limit", 1)
    monkeypatch.setattr(settings, "trusted_proxy", False)

    client = TestClient(app, base_url="http://localhost")
    assert (
        client.post(
            "/api/auth/register",
            json={"email": "xff1@example.com", "password": "correct-horse-battery"},
            headers={**CSRF_HEADERS, "X-Forwarded-For": "198.51.100.1"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/auth/register",
            json={"email": "xff2@example.com", "password": "correct-horse-battery"},
            headers={**CSRF_HEADERS, "X-Forwarded-For": "198.51.100.2"},
        ).status_code
        == 429
    )

    rate_limiter.reset()
    monkeypatch.setattr(settings, "trusted_proxy", True)
    assert (
        client.post(
            "/api/auth/register",
            json={"email": "xff3@example.com", "password": "correct-horse-battery"},
            headers={**CSRF_HEADERS, "X-Forwarded-For": "198.51.100.1"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/auth/register",
            json={"email": "xff4@example.com", "password": "correct-horse-battery"},
            headers={**CSRF_HEADERS, "X-Forwarded-For": "198.51.100.2"},
        ).status_code
        == 200
    )


def test_global_concurrent_session_cap_returns_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify hitting MAX_CONCURRENT_SESSIONS returns 503 with a clear message."""
    monkeypatch.setattr(settings, "max_concurrent_sessions", 2)
    monkeypatch.setattr(settings, "livekit_token_rate_limit", 50)
    monkeypatch.setattr(settings, "livekit_ip_rate_limit", 50)

    client = TestClient(app, base_url="http://localhost")
    _register_and_login(client, "cap@example.com")

    assert client.post("/api/livekit/token", json={}, headers=CSRF_HEADERS).status_code == 200
    assert client.post("/api/livekit/token", json={}, headers=CSRF_HEADERS).status_code == 200
    capped = client.post("/api/livekit/token", json={}, headers=CSRF_HEADERS)
    assert capped.status_code == 503
    assert "Maximum concurrent voice sessions reached" in capped.json()["detail"]
    session_store.reset()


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
    client = TestClient(app, base_url="https://api.speak2eat.example")
    resp = client.post(
        "/api/auth/register",
        json={"email": "secure@example.com", "password": "correct-horse-battery"},
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 200
    set_cookie = resp.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "secure" in set_cookie


def test_csrf_and_security_headers_enforced() -> None:
    """Verify CSRF header/Origin checks and API security response headers."""
    client = TestClient(app, base_url="http://localhost")

    no_header = client.post(
        "/api/auth/login",
        json={"email": "a@example.com", "password": "correct-horse-battery"},
    )
    assert no_header.status_code == 403
    assert no_header.headers.get("x-content-type-options") == "nosniff"
    assert no_header.headers.get("referrer-policy") == "no-referrer"
    assert no_header.headers.get("x-frame-options") == "DENY"

    foreign_origin = client.post(
        "/api/auth/login",
        json={"email": "a@example.com", "password": "correct-horse-battery"},
        headers={**CSRF_HEADERS, "Origin": "https://evil.example.com"},
    )
    assert foreign_origin.status_code == 403


def test_logout_bumps_session_version_and_invalidates_old_cookie() -> None:
    """Verify logout clears the cookie and rejects reuse of the old cookie."""
    client = TestClient(app, base_url="http://localhost")
    _register_and_login(client, "logout@example.com")
    old_cookie = client.cookies.get(SESSION_COOKIE_NAME)
    assert old_cookie

    assert client.get("/api/auth/me").status_code == 200
    logout_resp = client.post("/api/auth/logout", json={}, headers=CSRF_HEADERS)
    assert logout_resp.status_code == 200

    assert client.get("/api/auth/me").status_code == 401
    client.cookies.set(SESSION_COOKIE_NAME, old_cookie)
    assert client.get("/api/auth/me").status_code == 401
