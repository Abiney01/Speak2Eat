"""Tests for lazy agent settings, schema parity, and backend/agent defaults parity."""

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
