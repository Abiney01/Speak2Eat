"""Smoke tests for the Speak2Eat FastAPI backend."""

from fastapi.testclient import TestClient

from app.main import app
from app.settings import settings


def test_health() -> None:
    """Verify GET /health returns 200 and status ok."""
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ordering_disabled_by_default() -> None:
    """Verify ORDERING_ENABLED defaults to False."""
    assert settings.ordering_enabled is False
