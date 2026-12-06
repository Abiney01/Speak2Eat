"""Security and token tests for the Speak2Eat auth and LiveKit endpoints."""

import json

import jwt
from fastapi.testclient import TestClient
from livekit.api import TokenVerifier

from app.api.auth import SESSION_COOKIE_NAME, create_session_token
from app.api.livekit import AGENT_NAME
from app.main import app
from app.settings import settings

CSRF_HEADERS = {"X-Requested-With": "Speak2Eat"}


def test_unauthenticated_token_request_rejected() -> None:
    """Verify POST /api/livekit/token rejects requests without a session cookie."""
    client = TestClient(app, base_url="http://localhost")
    response = client.post("/api/livekit/token", json={}, headers=CSRF_HEADERS)
    assert response.status_code == 401


def test_expired_session_cookie_rejected() -> None:
    """Verify POST /api/livekit/token rejects an expired session cookie."""
    expired = create_session_token(
        "user-1",
        numeric_user_id=1,
        session_id="sess-1",
        session_version=1,
        ttl_seconds=-10,
    )
    client = TestClient(app, base_url="http://localhost")
    client.cookies.set(SESSION_COOKIE_NAME, expired)
    response = client.post("/api/livekit/token", json={}, headers=CSRF_HEADERS)
    assert response.status_code == 401


def test_tampered_session_cookie_rejected() -> None:
    """Verify POST /api/livekit/token rejects a tampered session cookie."""
    client = TestClient(app, base_url="http://localhost")
    client.cookies.set(SESSION_COOKIE_NAME, "not-a-valid-jwt")
    response = client.post("/api/livekit/token", json={}, headers=CSRF_HEADERS)
    assert response.status_code == 401


def test_authenticated_token_is_hardened_and_scoped() -> None:
    """Verify authenticated token has fresh room, short TTL, mic-only grant, and explicit dispatch."""
    client = TestClient(app, base_url="http://localhost")

    auth_resp = client.post(
        "/api/auth/register",
        json={"email": "Alice@example.com", "password": "correct-horse-battery"},
        headers=CSRF_HEADERS,
    )
    assert auth_resp.status_code == 200
    assert SESSION_COOKIE_NAME in auth_resp.cookies
    auth_body = auth_resp.json()
    assert auth_body["user_id"] == "user-1"
    assert auth_body["email"] == "alice@example.com"
    set_cookie = auth_resp.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie

    resp1 = client.post("/api/livekit/token", json={}, headers=CSRF_HEADERS)
    resp2 = client.post("/api/livekit/token", json={}, headers=CSRF_HEADERS)
    assert resp1.status_code == 200
    assert resp2.status_code == 200

    body1 = resp1.json()
    body2 = resp2.json()
    assert body1["identity"] == auth_body["user_id"]
    assert body1["room"].startswith("s2e-")
    assert body1["room"] != body2["room"]
    assert body1["url"] == settings.livekit_url

    claims = TokenVerifier(
        settings.livekit_api_key, settings.livekit_api_secret.get_secret_value()
    ).verify(body1["token"])
    assert claims.identity == auth_body["user_id"]
    assert claims.video.room_join is True
    assert claims.video.room == body1["room"]
    assert claims.video.can_publish is True
    assert claims.video.can_subscribe is True
    assert claims.video.can_publish_data is True
    assert list(claims.video.can_publish_sources) == ["microphone"]

    raw_claims = jwt.decode(
        body1["token"],
        settings.livekit_api_secret.get_secret_value(),
        algorithms=["HS256"],
    )
    assert raw_claims["exp"] - raw_claims["nbf"] <= settings.livekit_token_ttl_seconds

    assert claims.room_config is not None
    agents = list(claims.room_config.agents)
    assert len(agents) == 1
    assert agents[0].agent_name == AGENT_NAME
    meta = json.loads(agents[0].metadata)
    assert meta["user_id"] == auth_body["user_id"]
    assert meta["session_id"].startswith("sess-")


def test_livekit_token_rate_limit_triggers() -> None:
    """Verify POST /api/livekit/token returns 429 when rate limit is exceeded."""
    client = TestClient(app, base_url="http://localhost")
    auth_resp = client.post(
        "/api/auth/register",
        json={"email": "rate@example.com", "password": "correct-horse-battery"},
        headers=CSRF_HEADERS,
    )
    assert auth_resp.status_code == 200

    for _ in range(settings.livekit_token_rate_limit):
        resp = client.post("/api/livekit/token", json={}, headers=CSRF_HEADERS)
        assert resp.status_code == 200
        room = resp.json()["room"]
        rel = client.post("/api/livekit/release", json={"room": room}, headers=CSRF_HEADERS)
        assert rel.status_code == 200

    blocked = client.post("/api/livekit/token", json={}, headers=CSRF_HEADERS)
    assert blocked.status_code == 429
    assert "retry-after" in {k.lower() for k in blocked.headers}


def test_strict_cors_allowlist() -> None:
    """Verify CORS allows localhost:5173 and rejects untrusted origins."""
    client = TestClient(app, base_url="http://localhost")

    allowed = client.options(
        "/api/livekit/token",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    disallowed = client.options(
        "/api/livekit/token",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "access-control-allow-origin" not in disallowed.headers
