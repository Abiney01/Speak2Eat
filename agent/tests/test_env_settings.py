"""Tests for lazy agent settings, schema parity, and backend/agent defaults parity."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_agent_settings_no_import_time_env_reads() -> None:
    """Verify importing agent/settings.py performs no env reads and does not populate cache."""
    clean_env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"APP_ENV", "ORDERING_MODE", "OPENAI_API_KEY", "MOCK_SCENARIO", "LOG_TOOL_RESULTS"}
    }
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import settings; assert settings.get_agent_settings.cache_info().misses == 0; "
                "assert settings.get_agent_settings.cache_info().currsize == 0"
            ),
        ],
        cwd=str(REPO_ROOT / "agent"),
        env=clean_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_agent_embedding_dimensions_matches_schema() -> None:
    """Verify agent embedding_dimensions matches vector(512) and HNSW definition."""
    from settings import AgentSettings

    cfg = AgentSettings.from_env()
    schema_text = (REPO_ROOT / "backend" / "prisma" / "schema.prisma").read_text(encoding="utf-8")
    readme_text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    match = re.search(r"vector\((\d+)\)", schema_text)
    assert match is not None
    assert cfg.embedding_dimensions == int(match.group(1)) == 512
    assert "ix_dish_embeddings_embedding_hnsw" in readme_text
    assert "vector_cosine_ops" in readme_text


def test_shared_defaults_parity_with_backend() -> None:
    """Verify shared limit defaults in agent/settings.py match backend/app/settings.py."""
    from settings import AgentSettings

    cfg = AgentSettings.from_env()
    backend_settings_text = (REPO_ROOT / "backend" / "app" / "settings.py").read_text(encoding="utf-8")

    dur_match = re.search(r"max_session_duration_seconds:\s*int\s*=\s*(\d+)", backend_settings_text)
    daily_match = re.search(r"max_user_daily_tokens:\s*int\s*=\s*(\d+)", backend_settings_text)
    assert dur_match is not None and daily_match is not None
    assert cfg.max_session_duration_seconds == int(dur_match.group(1))
    assert cfg.max_user_daily_tokens == int(daily_match.group(1))


def test_agent_production_startup_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify agent refuses production boot on dev flags, simulated mode, or default secrets."""
    from settings import AgentSettings, validate_agent_startup_settings

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "prod-secret-value")
    monkeypatch.setenv("AGENT_INTERNAL_SECRET", "prod-agent-internal-secret-value-0123456789")

    monkeypatch.setenv("ORDERING_MODE", "")
    validate_agent_startup_settings(AgentSettings.from_env())

    monkeypatch.setenv("ORDERING_MODE", "simulated")
    with pytest.raises(RuntimeError, match="simulated"):
        validate_agent_startup_settings(AgentSettings.from_env())

    monkeypatch.setenv("ORDERING_MODE", "disabled")
    monkeypatch.setenv("MOCK_SCENARIO", "timeout")
    with pytest.raises(RuntimeError, match="MOCK_SCENARIO"):
        validate_agent_startup_settings(AgentSettings.from_env())

    monkeypatch.delenv("MOCK_SCENARIO", raising=False)
    monkeypatch.setenv("LOG_TOOL_RESULTS", "true")
    with pytest.raises(RuntimeError, match="LOG_TOOL_RESULTS"):
        validate_agent_startup_settings(AgentSettings.from_env())

    # Live with every guard passing still refuses to boot until SwiggyProvider ships
    monkeypatch.delenv("LOG_TOOL_RESULTS", raising=False)
    monkeypatch.setenv("ORDERING_MODE", "live")
    monkeypatch.setenv("SWIGGY_LIVE_ENABLED", "true")
    monkeypatch.setenv("SWIGGY_OAUTH_CLIENT_ID", "cid-123")
    monkeypatch.setenv("SWIGGY_MCP_FOOD_URL", "https://mcp.swiggy.com/food")
    with pytest.raises(RuntimeError, match="live provider not available in this build"):
        validate_agent_startup_settings(AgentSettings.from_env())


@pytest.mark.parametrize(
    ("raw_val", "expected"),
    [
        ("", 12),
        ("abc", 12),
        ("0", 1),
        ("-5", 1),
        (" 12 ", 12),
    ],
)
def test_env_int_parsing_table(
    monkeypatch: pytest.MonkeyPatch, raw_val: str, expected: int
) -> None:
    """Verify _env_int preserves exact legacy parsing across edge-case inputs."""
    from settings import _env_int

    monkeypatch.setenv("MAX_TURNS_PER_MINUTE", raw_val)
    assert _env_int("MAX_TURNS_PER_MINUTE", 12) == expected


def test_agent_settings_normalization_and_secret_redaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify AgentSettings normalizes strings once and never exposes secrets in repr/str."""
    from settings import AgentSettings

    openai_secret = "sk-super-secret-openai-value"
    lk_secret = "super-secret-livekit-value"
    monkeypatch.setenv("OPENAI_API_KEY", f"  {openai_secret}  ")
    monkeypatch.setenv("LIVEKIT_API_SECRET", lk_secret)
    monkeypatch.setenv("FILLER_STYLE", " CASUAL ")
    monkeypatch.setenv("HOLDING_LINE_THRESHOLD_MS", " 1800 ")
    monkeypatch.setenv("KOKORO_BASE_URL", " http://localhost:8880/v1 ")
    monkeypatch.setenv("KOKORO_VOICE", " af_alloy ")

    cfg = AgentSettings.from_env()
    assert cfg.filler_style == "casual"
    assert cfg.holding_line_threshold_ms == "1800"
    assert cfg.kokoro_base_url == "http://localhost:8880/v1"
    assert cfg.kokoro_voice == "af_alloy"
    assert openai_secret not in repr(cfg)
    assert openai_secret not in str(cfg)
    assert lk_secret not in repr(cfg)
    assert lk_secret not in str(cfg)
    assert cfg.openai_api_key.get_secret_value() == openai_secret
    assert cfg.livekit_api_secret.get_secret_value() == lk_secret


@pytest.mark.asyncio
async def test_agent_startup_banner_contains_no_secrets(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Verify agent startup banner logs env, ordering_mode, and provider label with no secrets."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock

    import agent as agent_module
    from settings import get_agent_settings

    caplog.set_level("INFO")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ORDERING_MODE", "simulated")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-agent-banner-secret-key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "agent-banner-lk-secret")
    get_agent_settings.cache_clear()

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

    fake_ctx = SimpleNamespace(
        connect=AsyncMock(),
        room=SimpleNamespace(name="r1", on=MagicMock(), local_participant=SimpleNamespace(publish_data=AsyncMock())),
        job=SimpleNamespace(metadata=json.dumps({"user_id": "u1", "session_id": "s1", "room": "r1"})),
    )
    await agent_module.entrypoint(fake_ctx)

    banners = [r.message for r in caplog.records if "Speak2Eat agent starting:" in r.message]
    assert len(banners) == 1
    assert "env=development ordering_mode=simulated provider=mock" in banners[0]
    assert "sk-agent-banner-secret-key" not in banners[0]
    assert "agent-banner-lk-secret" not in banners[0]


def test_agent_placeholder_table_and_prod_refusals(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify agent refuses empty, placeholder, too_short, and matches_livekit_secret in production."""
    import secrets

    from env import agent_internal_secret_failures, is_placeholder_secret
    from settings import AgentSettings, validate_agent_startup_settings

    gen = secrets.token_urlsafe(32)
    assert is_placeholder_secret(gen) is False
    assert is_placeholder_secret("change-me-please") is True
    assert is_placeholder_secret("secret") is True
    assert is_placeholder_secret("a" * 40) is True
    assert is_placeholder_secret("my-legit-secret-token-with-32-plus-chars") is False
    assert agent_internal_secret_failures("my-legit-secret-token-with-32-plus-chars", "other") == []

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ORDERING_MODE", "disabled")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "prod-livekit-secret-value-0123456789")
    for bad_val, expected_tag in (
        ("", "empty"),
        ("change-me-please", "placeholder"),
        ("too-short-unique-chars-123", "too_short"),
        ("prod-livekit-secret-value-0123456789", "matches_livekit_secret"),
    ):
        monkeypatch.setenv("AGENT_INTERNAL_SECRET", bad_val)
        with pytest.raises(RuntimeError, match=expected_tag):
            validate_agent_startup_settings(AgentSettings.from_env())


def test_agent_settings_and_limits_repr_str_and_strip(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify AgentSettings and AgentLimitsConfig strip secrets and never leak them in repr/str."""
    from limits import AgentLimitsConfig
    from settings import AgentSettings, get_agent_settings

    raw_agent = "agent-secret-with-32-plus-chars-0123456"
    raw_lk = "lk-secret-with-32-plus-chars-01234567"
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("AGENT_INTERNAL_SECRET", f" {raw_agent}\n")
    monkeypatch.setenv("LIVEKIT_API_SECRET", f"\t{raw_lk} ")
    get_agent_settings.cache_clear()

    cfg = get_agent_settings()
    limits_cfg = AgentLimitsConfig.from_env()
    assert cfg.agent_internal_secret.get_secret_value() == raw_agent
    assert cfg.livekit_api_secret.get_secret_value() == raw_lk
    assert limits_cfg.agent_secret.get_secret_value() == raw_agent

    for obj in (cfg, limits_cfg, AgentSettings.from_env()):
        assert raw_agent not in repr(obj)
        assert raw_agent not in str(obj)
        assert raw_lk not in repr(obj)
        assert raw_lk not in str(obj)


@pytest.mark.asyncio
async def test_agent_failed_persist_never_logs_secret(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify failed _persist_placed_order never logs X-Agent-Secret."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    import backend_client
    from settings import get_agent_settings

    secret_val = "persist-log-test-agent-secret-0123456789"
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("AGENT_INTERNAL_SECRET", secret_val)
    get_agent_settings.cache_clear()

    class _FailClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "_FailClient":  # noqa: PYI034
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        post = AsyncMock(return_value=SimpleNamespace(status_code=401))

    fail_client = _FailClient()
    monkeypatch.setattr(backend_client, "get_shared_http_client", lambda: fail_client)
    caplog.set_level("DEBUG")
    gate_result = SimpleNamespace(
        order_ref="sim-1",
        total_paise=10000,
        placed_at="2026-12-06T00:00:00Z",
        placed_cart={
            "provider": "SWIGGY",
            "restaurant_id": "rest-1",
            "restaurant_name": "Dosa Plaza",
            "items": [{"id": "dosa-1", "name": "Dosa", "quantity": 1, "price_paise": 10000}],
            "fees_paise": 0,
        },
    )
    await backend_client._persist_placed_order(
        user_id="1",
        ordering_mode="simulated",
        idempotency_key="k1",
        gate_result=gate_result,
    )
    assert secret_val not in caplog.text
