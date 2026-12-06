"""Tests for canonical env parsing, settings guards, and static guardrails."""

import importlib.util
import logging
import re
from pathlib import Path

import pytest

from app.env import (
    is_disallowed_live_url,
    is_truthy_flag,
    parse_app_env,
    parse_ordering_mode,
    reset_env_warnings,
)
from app.settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("url", "expected_disallowed"),
    [
        ("", True),
        ("   ", True),
        ("http://mcp.swiggy.com/food", True),
        ("https://user:pass@mcp.swiggy.com/food", True),
        ("https://[fe80::1%eth0]/mcp", True),
        ("https://localhost/mcp", True),
        ("https://intranet/mcp", True),
        ("https://service.local/mcp", True),
        ("https://api.localhost/mcp", True),
        ("https://api.internal/mcp", True),
        ("https://api.localdomain/mcp", True),
        ("https://swiggy-simulator.example.com/mcp", True),
        ("https://127.1/mcp", True),
        ("https://2130706433/mcp", True),
        ("https://127.0.0.1/mcp", True),
        ("https://0.0.0.0/mcp", True),
        ("https://[::1]/mcp", True),
        ("https://[::ffff:127.0.0.1]/mcp", True),
        ("https://10.0.0.1/mcp", True),
        ("https://172.16.0.1/mcp", True),
        ("https://192.168.1.1/mcp", True),
        ("https://169.254.169.254/mcp", True),
        ("https://mcp.swiggy.com/food", False),
        ("https://8.8.8.8/mcp", False),
    ],
)
def test_is_disallowed_live_url_table(url: str, expected_disallowed: bool) -> None:
    """Verify is_disallowed_live_url enforces https and rejects all non-public/local targets."""
    assert is_disallowed_live_url(url) is expected_disallowed


def test_single_warning_per_process_without_raw_values(caplog: pytest.LogCaptureFixture) -> None:
    """Unrecognized APP_ENV or ORDERING_MODE logs once per process and never echoes raw input."""
    reset_env_warnings()
    caplog.set_level(logging.WARNING)

    assert parse_app_env("secret-staging-val") == "production"
    assert parse_app_env("another-bad-val") == "production"
    app_warnings = [r for r in caplog.records if "APP_ENV" in r.message]
    assert len(app_warnings) == 1
    assert "secret-staging-val" not in app_warnings[0].message

    caplog.clear()
    assert parse_ordering_mode("secret-mode-val", app_env="development") == "disabled"
    assert parse_ordering_mode("second-bad-mode", app_env="development") == "disabled"
    mode_warnings = [r for r in caplog.records if "ORDERING_MODE" in r.message]
    assert len(mode_warnings) == 1
    assert "secret-mode-val" not in mode_warnings[0].message


def test_setters_reparse_through_guards() -> None:
    """Verify test-only setters write raw fields and re-run canonical guards."""
    s = Settings(_env_file=None, app_env="development", ordering_mode="disabled")
    s.ordering_mode = "live"
    assert s.ordering_mode == "disabled"

    s_prod = Settings(
        _env_file=None,
        app_env="production",
        session_secret="a" * 32,
        token_encryption_keys=["B" * 43 + "="],
        livekit_api_key="prodkey",
        livekit_api_secret="prodsecret",
        database_url="postgresql://prod:prodpass@db.example.com:5432/voicefood",
    )
    s_prod.ordering_mode = "simulated"
    assert s_prod.ordering_mode == "disabled"


def test_production_startup_validation() -> None:
    """Verify production boot allows empty ORDERING_MODE and refuses dev flags/modes."""
    prod_base = {
        "_env_file": None,
        "app_env": "production",
        "session_secret": "a" * 32,
        "token_encryption_keys": ["B" * 43 + "="],
        "livekit_api_key": "prodkey",
        "livekit_api_secret": "prodsecret",
        "database_url": "postgresql://prod:prodpass@db.example.com:5432/voicefood",
    }

    # Empty ORDERING_MODE means disabled and must not block boot
    s_empty = Settings(ordering_mode="", **prod_base)
    assert s_empty.ordering_mode == "disabled"
    s_empty.validate_production_startup()

    # Simulated, unrecognized mode, MOCK_SCENARIO, LOG_TOOL_RESULTS all refuse boot
    with pytest.raises(RuntimeError, match="simulated"):
        Settings(ordering_mode="simulated", **prod_base).validate_production_startup()
    with pytest.raises(RuntimeError, match="ORDERING_MODE"):
        Settings(ordering_mode="typo", **prod_base).validate_production_startup()
    with pytest.raises(RuntimeError, match="MOCK_SCENARIO"):
        Settings(mock_scenario="timeout", **prod_base).validate_production_startup()
    with pytest.raises(RuntimeError, match="LOG_TOOL_RESULTS"):
        Settings(log_tool_results="true", **prod_base).validate_production_startup()

    # Unrecognized APP_ENV fails closed to production and names APP_ENV explicitly
    with pytest.raises(ValueError, match="APP_ENV"):
        Settings(_env_file=None, app_env="staging", session_secret="short")


def test_backend_and_agent_env_files_identical() -> None:
    """Verify agent/env.py is an exact mirror of backend/app/env.py after its header."""
    backend_env = (REPO_ROOT / "backend" / "app" / "env.py").read_text(encoding="utf-8")
    agent_lines = (REPO_ROOT / "agent" / "env.py").read_text(encoding="utf-8").splitlines(keepends=True)
    assert agent_lines[0].startswith("# MIRROR FILE:")
    assert "".join(agent_lines[1:]) == backend_env


def test_parity_with_agent_env_parser() -> None:
    """Verify backend/app/env.py and agent/env.py return identical results across flag matrix."""
    spec = importlib.util.spec_from_file_location("agent_env_mirror", REPO_ROOT / "agent" / "env.py")
    assert spec is not None and spec.loader is not None
    agent_env = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(agent_env)

    flag_values = ("y", "t", "TRUE", "1", "on", "true", "false", "0", "")
    for val in flag_values:
        assert is_truthy_flag(val) == agent_env.is_truthy_flag(val)

    for raw_env in ("", "dev", "development", "prod", "production", "staging"):
        reset_env_warnings()
        agent_env.reset_env_warnings()
        b_env = parse_app_env(raw_env)
        a_env = agent_env.parse_app_env(raw_env)
        assert b_env == a_env

        for raw_mode in ("", "disabled", "simulated", "live", "yes"):
            for flag in flag_values:
                b_flag = is_truthy_flag(flag)
                a_flag = agent_env.is_truthy_flag(flag)
                b_mode = parse_ordering_mode(
                    raw_mode,
                    app_env=b_env,
                    swiggy_live_enabled=b_flag,
                    swiggy_oauth_client_id="cid",
                    swiggy_mcp_food_url="https://mcp.swiggy.com/food",
                )
                a_mode = agent_env.parse_ordering_mode(
                    raw_mode,
                    app_env=a_env,
                    swiggy_live_enabled=a_flag,
                    swiggy_oauth_client_id="cid",
                    swiggy_mcp_food_url="https://mcp.swiggy.com/food",
                )
                assert b_mode == a_mode


def test_no_raw_env_comparisons_or_test_setter_assignments() -> None:
    """Guard against raw APP_ENV/ORDERING_MODE reads or test-setter writes outside env/settings."""
    forbidden_patterns = (
        re.compile(r"\b(app_env_raw|ordering_mode_raw)\b"),
        re.compile(r"""os\.(?:getenv|environ(?:\.get)?)\(\s*["'](?:APP_ENV|ORDERING_MODE)["']"""),
        re.compile(r"""os\.environ\[\s*["'](?:APP_ENV|ORDERING_MODE)["']\s*\]"""),
        re.compile(r"""(?:app_env|ordering_mode)\.strip\(\)\.lower\(\)"""),
        re.compile(r"""\bsettings\.(?:app_env|ordering_mode)\s*=(?!=)"""),
    )
    roots = (REPO_ROOT / "backend" / "app", REPO_ROOT / "agent")
    for root in roots:
        for py_file in root.rglob("*.py"):
            if ".venv" in py_file.parts or "tests" in py_file.parts:
                continue
            if py_file.name in {"env.py", "settings.py"}:
                continue
            text = py_file.read_text(encoding="utf-8")
            for pattern in forbidden_patterns:
                assert not pattern.search(text), f"Forbidden pattern {pattern.pattern} in {py_file}"
