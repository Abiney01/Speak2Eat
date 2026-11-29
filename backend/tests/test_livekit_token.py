"""Unit tests for the LiveKit token endpoint."""

from fastapi.testclient import TestClient
from livekit.api import TokenVerifier

from app.main import app
from app.settings import settings


def test_create_livekit_token_with_params() -> None:
    """Verify POST /api/livekit/token returns a valid signed JWT for the requested room."""
    client = TestClient(app)
    response = client.post(
        "/api/livekit/token",
        json={"room": "test-room", "identity": "alice"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["room"] == "test-room"
    assert body["identity"] == "alice"
    assert body["url"] == settings.livekit_url

    claims = TokenVerifier(
        settings.livekit_api_key, settings.livekit_api_secret
    ).verify(body["token"])
    assert claims.identity == "alice"
    assert claims.video.room_join is True
    assert claims.video.room == "test-room"


def test_create_livekit_token_defaults() -> None:
    """Verify POST /api/livekit/token works with an empty body and generates an identity."""
    client = TestClient(app)
    response = client.post("/api/livekit/token")
    assert response.status_code == 200
    body = response.json()
    assert body["room"] == "speak2eat-room"
    assert body["identity"].startswith("user-")

    claims = TokenVerifier(
        settings.livekit_api_key, settings.livekit_api_secret
    ).verify(body["token"])
    assert claims.identity == body["identity"]
    assert claims.video.room == "speak2eat-room"
