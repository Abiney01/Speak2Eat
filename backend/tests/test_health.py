"""Smoke tests for the Speak2Eat FastAPI backend."""

import pytest
from fastapi.testclient import TestClient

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


def test_ordering_mode_invalid_value_fails_closed(caplog: pytest.LogCaptureFixture) -> None:
    """Verify invalid ORDERING_MODE values fail closed to disabled with one warning."""
    caplog.set_level("WARNING")
    for bad_value in ("yes", "", "   "):
        s = Settings(_env_file=None, ordering_mode=bad_value)
        assert s.ordering_mode == "disabled"
    warnings = [r for r in caplog.records if "Unrecognized ORDERING_MODE" in r.message]
    assert len(warnings) == 1


def test_ordering_enabled_ignored() -> None:
    """Verify ORDERING_ENABLED is no longer a fallback or alias."""
    s = Settings(_env_file=None, ordering_enabled="true")  # type: ignore[call-arg]
    assert s.ordering_mode == "disabled"


def test_ordering_mode_live_requires_production_and_swiggy_guard() -> None:
    """Verify ORDERING_MODE=live fails closed unless all production guards pass."""
    prod_base = {
        "_env_file": None,
        "app_env": "production",
        "session_secret": "a" * 32,
        "token_encryption_keys": ["B" * 43 + "="],
        "livekit_api_key": "prodkey",
        "livekit_api_secret": "prodsecret",
        "agent_internal_secret": "prod-agent-internal-secret-value-0123456789",
        "database_url": "postgresql://prod:prodpass@localhost:5432/voicefood",
    }

    s_dev = Settings(
        _env_file=None,
        ordering_mode="live",
        app_env="dev",
        swiggy_live_enabled="true",
        swiggy_oauth_client_id="client-123",
        swiggy_mcp_food_url="https://mcp.swiggy.com/food",
    )
    assert s_dev.ordering_mode == "disabled"

    s_no_flag = Settings(
        ordering_mode="live",
        swiggy_live_enabled="false",
        swiggy_oauth_client_id="client-123",
        swiggy_mcp_food_url="https://mcp.swiggy.com/food",
        **prod_base,
    )
    assert s_no_flag.ordering_mode == "disabled"
    with pytest.raises(RuntimeError, match="SWIGGY_LIVE_ENABLED"):
        s_no_flag.validate_production_startup()

    for bad_url in (
        "http://localhost:9000/mcp",
        "http://127.0.0.1:9000/mcp",
        "https://swiggy-simulator.example.com/mcp",
    ):
        s_bad_url = Settings(
            ordering_mode="live",
            swiggy_live_enabled="true",
            swiggy_oauth_client_id="client-123",
            swiggy_mcp_food_url=bad_url,
            **prod_base,
        )
        assert s_bad_url.ordering_mode == "disabled"
        with pytest.raises(RuntimeError, match="SWIGGY_MCP_FOOD_URL"):
            s_bad_url.validate_production_startup()

    s_no_cid = Settings(
        ordering_mode="live",
        swiggy_live_enabled="true",
        swiggy_oauth_client_id="",
        swiggy_mcp_food_url="https://mcp.swiggy.com/food",
        **prod_base,
    )
    assert s_no_cid.ordering_mode == "disabled"
    with pytest.raises(RuntimeError, match="SWIGGY_OAUTH_CLIENT_ID"):
        s_no_cid.validate_production_startup()

    s_ok = Settings(
        ordering_mode="live",
        swiggy_live_enabled="true",
        swiggy_oauth_client_id="client-123",
        swiggy_mcp_food_url="https://mcp.swiggy.com/food",
        **prod_base,
    )
    assert s_ok.ordering_mode == "live"
    with pytest.raises(RuntimeError, match="live provider not available in this build"):
        s_ok.validate_production_startup()
