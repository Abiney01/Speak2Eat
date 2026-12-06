"""Smoke tests for the Speak2Eat FastAPI backend."""

from fastapi.testclient import TestClient

import pytest
from pydantic import ValidationError

from app.main import app
from app.settings import Settings, settings


def test_health() -> None:
    """Verify GET /health returns 200 and status ok."""
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ordering_disabled_by_default() -> None:
    """Verify ORDERING_MODE defaults to disabled."""
    assert settings.ordering_mode == "disabled"


def test_ordering_mode_simulated_accepted_in_dev() -> None:
    """Verify ORDERING_MODE=simulated is accepted in dev."""
    s = Settings(_env_file=None, ordering_mode="simulated", app_env="dev")
    assert s.ordering_mode == "simulated"


def test_ordering_mode_invalid_value_rejected() -> None:
    """Verify invalid ORDERING_MODE values (e.g. 'yes', empty) are rejected."""
    for bad_value in ("yes", "", "   "):
        with pytest.raises(ValidationError, match="ORDERING_MODE must be one of"):
            Settings(_env_file=None, ordering_mode=bad_value)  # type: ignore[arg-type]


def test_ordering_enabled_deprecated_alias() -> None:
    """Verify ORDERING_ENABLED=false warns/maps to disabled, conflicts raise, and true raises."""
    with pytest.warns(DeprecationWarning, match="ORDERING_ENABLED is deprecated"):
        s = Settings(_env_file=None, ordering_enabled=False)
    assert s.ordering_mode == "disabled"

    with pytest.raises(ValidationError, match="Conflicting settings"):
        Settings(_env_file=None, ordering_enabled=False, ordering_mode="simulated")

    with pytest.raises(ValidationError, match="ORDERING_ENABLED is deprecated"):
        Settings(_env_file=None, ordering_enabled=True)


def test_ordering_mode_live_requires_production_and_swiggy_guard() -> None:
    """Verify ORDERING_MODE=live fails unless APP_ENV=production, live flag, and non-local URL are set."""
    prod_base = {
        "_env_file": None,
        "app_env": "production",
        "session_secret": "a" * 32,
        "token_encryption_keys": ["B" * 43 + "="],
        "livekit_api_key": "prodkey",
        "livekit_api_secret": "prodsecret",
        "database_url": "postgresql://prod:prodpass@localhost:5432/voicefood",
    }

    with pytest.raises(ValidationError, match="APP_ENV='production'"):
        Settings(
            _env_file=None,
            ordering_mode="live",
            app_env="dev",
            swiggy_live_enabled=True,
            swiggy_oauth_client_id="client-123",
            swiggy_mcp_food_url="https://mcp.swiggy.com/food",
        )

    with pytest.raises(ValidationError, match="SWIGGY_LIVE_ENABLED=true"):
        Settings(
            ordering_mode="live",
            swiggy_live_enabled=False,
            swiggy_oauth_client_id="client-123",
            swiggy_mcp_food_url="https://mcp.swiggy.com/food",
            **prod_base,
        )

    with pytest.raises(ValidationError, match="localhost"):
        Settings(
            ordering_mode="live",
            swiggy_live_enabled=True,
            swiggy_oauth_client_id="client-123",
            swiggy_mcp_food_url="http://localhost:9000/mcp",
            **prod_base,
        )

    with pytest.raises(ValidationError, match="localhost"):
        Settings(
            ordering_mode="live",
            swiggy_live_enabled=True,
            swiggy_oauth_client_id="client-123",
            swiggy_mcp_food_url="http://127.0.0.1:9000/mcp",
            **prod_base,
        )

    with pytest.raises(ValidationError, match="simulator"):
        Settings(
            ordering_mode="live",
            swiggy_live_enabled=True,
            swiggy_oauth_client_id="client-123",
            swiggy_mcp_food_url="https://swiggy-simulator.example.com/mcp",
            **prod_base,
        )

    with pytest.raises(ValidationError, match="SWIGGY_OAUTH_CLIENT_ID"):
        Settings(
            ordering_mode="live",
            swiggy_live_enabled=True,
            swiggy_oauth_client_id="",
            swiggy_mcp_food_url="https://mcp.swiggy.com/food",
            **prod_base,
        )
