"""Tests for canonical env parsing, settings guards, and static guardrails."""

import importlib.util
import json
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
        agent_internal_secret="prod-agent-internal-secret-value-0123456789",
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
        "agent_internal_secret": "prod-agent-internal-secret-value-0123456789",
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


@pytest.mark.asyncio
async def test_backend_startup_banner_contains_no_secrets(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Verify backend lifespan startup banner logs env, ordering_mode, provider with no secrets."""
    from pydantic import SecretStr

    from app.main import app, lifespan
    from app.settings import settings

    caplog.set_level("INFO")
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "ordering_mode", "simulated")
    monkeypatch.setattr(settings, "livekit_api_secret", SecretStr("backend-banner-secret"))

    async with lifespan(app):
        pass

    banners = [r.message for r in caplog.records if "Speak2Eat backend starting:" in r.message]
    assert len(banners) == 1
    assert "env=development ordering_mode=simulated provider=mock" in banners[0]
    assert "backend-banner-secret" not in banners[0]


def test_production_template_fails_validation() -> None:
    """Verify .env.production.example copied unchanged fails production startup validation."""
    from pydantic import ValidationError

    prod_tpl = REPO_ROOT / ".env.production.example"
    with pytest.raises((ValidationError, RuntimeError, ValueError)):
        Settings(_env_file=prod_tpl).validate_production_startup()


def test_env_template_drift_and_gitignore() -> None:
    """Verify all settings vars appear in all templates, no dead template vars, and gitignore."""
    import subprocess

    def _parse_keys(path: Path) -> set[str]:
        keys: set[str] = set()
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            keys.add(stripped.split("=", 1)[0].strip())
        return keys

    example_keys = _parse_keys(REPO_ROOT / ".env.example")
    dev_keys = _parse_keys(REPO_ROOT / ".env.development.example")
    prod_keys = _parse_keys(REPO_ROOT / ".env.production.example")
    assert example_keys == dev_keys == prod_keys

    # Every variable read by agent/settings.py must be in the templates
    agent_settings_src = (REPO_ROOT / "agent" / "settings.py").read_text(encoding="utf-8")
    agent_env_vars = set(re.findall(r"""(?:os\.getenv|_env_int)\(\s*["']([A-Z0-9_]+)["']""", agent_settings_src))
    assert agent_env_vars <= example_keys, f"Missing agent vars in templates: {agent_env_vars - example_keys}"

    # Every variable in backend/app/settings.py (excluding singular legacy aliases) must be in templates
    legacy_aliases = {"SESSION_SECRET", "TOKEN_ENCRYPTION_KEY"}
    backend_vars = {
        name.upper()
        for name, field in Settings.model_fields.items()
        if name not in {"app_env_raw", "ordering_mode_raw"}
    } | {"APP_ENV", "ORDERING_MODE"}
    expected_backend_vars = backend_vars - legacy_aliases
    assert expected_backend_vars <= example_keys, (
        f"Missing backend vars in templates: {expected_backend_vars - example_keys}"
    )

    # Every template variable must be read by backend, agent, or docker-compose.yml
    compose_text = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    compose_vars = set(re.findall(r"\$\{([A-Z0-9_]+)", compose_text))
    all_used_vars = agent_env_vars | expected_backend_vars | compose_vars
    assert example_keys <= all_used_vars, f"Dead vars in templates: {example_keys - all_used_vars}"

    # Verify .env is ignored and all three example files are NOT ignored
    for tracked in (".env.example", ".env.development.example", ".env.production.example"):
        res = subprocess.run(["git", "check-ignore", tracked], cwd=str(REPO_ROOT), check=False)
        assert res.returncode == 1, f"{tracked} should not be gitignored"
    ignored = subprocess.run(["git", "check-ignore", ".env"], cwd=str(REPO_ROOT), check=False)
    assert ignored.returncode == 0, ".env must be gitignored"


def test_check_env_templates_and_rules(tmp_path: Path) -> None:
    """Verify check_env.py passes dev template, fails prod template, and never prints values."""
    import importlib.util as ilu

    spec = ilu.spec_from_file_location("check_env_mod", REPO_ROOT / "scripts" / "check_env.py")
    assert spec is not None and spec.loader is not None
    check_env = ilu.module_from_spec(spec)
    spec.loader.exec_module(check_env)

    # Unchanged dev template fails only dev_agent_internal_secret ("run init --ensure-secrets")
    assert check_env.main(["--profile", "development", "--file", str(REPO_ROOT / ".env.development.example")]) == 1
    dev_tpl_results = {
        r: (ok, msg)
        for r, ok, msg in check_env.check_env_dict(
            check_env.parse_env_file(REPO_ROOT / ".env.development.example"),
            profile="development",
        )
    }
    assert dev_tpl_results["dev_agent_internal_secret"] == (False, "run init --ensure-secrets")
    assert all(ok for r, (ok, _) in dev_tpl_results.items() if r != "dev_agent_internal_secret")
    assert check_env.main(["--profile", "production", "--file", str(REPO_ROOT / ".env.production.example")]) == 1

    # Flag ORDERING_ENABLED leftover, bad bool (y), and secret-looking VITE_ variable
    bad_dev = tmp_path / ".env.bad"
    bad_dev.write_text(
        "APP_ENV=development\n"
        "ORDERING_ENABLED=false\n"
        "SWIGGY_LIVE_ENABLED=y\n"
        "VITE_OPENAI_API_KEY=sk-secret-value-never-print\n",
        encoding="utf-8",
    )
    results = {r: ok for r, ok, _ in check_env.check_env_dict(check_env.parse_env_file(bad_dev), profile="development")}
    assert results["no_ordering_enabled_leftover"] is False
    assert results["boolean_flag_syntax"] is False
    assert results["no_vite_secrets"] is False


def test_check_env_and_validate_production_parity(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Verify check_env.py and validate_production_startup agree over a matrix of env files."""
    import importlib.util as ilu

    from cryptography.fernet import Fernet
    from pydantic import ValidationError

    spec = ilu.spec_from_file_location("check_env_mod", REPO_ROOT / "scripts" / "check_env.py")
    assert spec is not None and spec.loader is not None
    check_env = ilu.module_from_spec(spec)
    spec.loader.exec_module(check_env)

    valid_fernet = Fernet.generate_key().decode("utf-8")
    valid_session = "s" * 40
    base_prod = {
        "APP_ENV": "production",
        "ORDERING_MODE": "disabled",
        "SWIGGY_LIVE_ENABLED": "false",
        "MOCK_SCENARIO": "",
        "LOG_TOOL_RESULTS": "false",
        "SESSION_SECRETS": json.dumps([valid_session]),
        "TOKEN_ENCRYPTION_KEYS": json.dumps([valid_fernet]),
        "LIVEKIT_API_KEY": "prodkey",
        "LIVEKIT_API_SECRET": "prodsecret",
        "AGENT_INTERNAL_SECRET": "prod-agent-internal-secret-value-0123456789",
        "DATABASE_URL": "postgresql://prod:prodpass@db.example.com:5432/voicefood",
    }

    cases: list[tuple[dict[str, str], bool]] = [
        (dict(base_prod), True),
        ({**base_prod, "APP_ENV": ""}, False),
        ({**base_prod, "ORDERING_MODE": "simulated"}, False),
        ({**base_prod, "ORDERING_MODE": "live", "SWIGGY_LIVE_ENABLED": "false"}, False),
        ({**base_prod, "MOCK_SCENARIO": "timeout"}, False),
        ({**base_prod, "LOG_TOOL_RESULTS": "true"}, False),
        ({**base_prod, "LIVEKIT_API_SECRET": "secret"}, False),
        ({**base_prod, "AGENT_INTERNAL_SECRET": ""}, False),
        ({**base_prod, "AGENT_INTERNAL_SECRET": "change-me-please"}, False),
        ({**base_prod, "AGENT_INTERNAL_SECRET": "short-secret-12345"}, False),
        ({**base_prod, "AGENT_INTERNAL_SECRET": "prodsecret"}, False),
        ({**base_prod, "DATABASE_URL": "postgresql://app:app@localhost:5432/voicefood"}, False),
        ({**base_prod, "SESSION_SECRETS": json.dumps(["short"])}, False),
    ]

    for idx, (env_map, expected_ok) in enumerate(cases):
        env_file = tmp_path / f".env.case{idx}"
        env_file.write_text("\n".join(f"{k}={v}" for k, v in env_map.items()), encoding="utf-8")

        rc = check_env.main(["--profile", "production", "--file", str(env_file)])
        captured = capsys.readouterr()
        assert valid_session not in captured.out
        assert valid_fernet not in captured.out
        assert (rc == 0) is expected_ok

        # Backend startup validation parity (note: empty APP_ENV defaults to dev in Settings,
        # whereas check-env --profile production explicitly requires APP_ENV=production).
        if env_map.get("APP_ENV") == "production":
            try:
                Settings(_env_file=env_file).validate_production_startup()
                backend_ok = True
            except (ValidationError, RuntimeError, ValueError):
                backend_ok = False
            assert backend_ok is expected_ok


def test_placeholder_and_low_entropy_secret_table() -> None:
    """Verify whole-value/prefix placeholder matching and low-entropy rules."""
    import secrets

    from app.env import agent_internal_secret_failures, is_placeholder_secret

    generated = secrets.token_urlsafe(32)
    assert is_placeholder_secret(generated) is False
    assert agent_internal_secret_failures(generated, "other-livekit-secret") == []

    assert is_placeholder_secret("change-me-please") is True
    assert is_placeholder_secret("secret") is True
    assert is_placeholder_secret("a" * 40) is True

    legit_with_secret = "my-legit-secret-token-with-32-plus-chars"
    assert is_placeholder_secret(legit_with_secret) is False
    assert agent_internal_secret_failures(legit_with_secret, "other-livekit-secret") == []


def test_settings_secretstr_strip_and_no_repr_leak() -> None:
    """Verify str/SecretStr strip validator and that repr/str never expose secret values."""
    from pydantic import SecretStr

    raw_agent = "agent-secret-with-32-plus-chars-0123456"
    raw_lk = "lk-secret-with-32-plus-chars-01234567"
    s1 = Settings(_env_file=None, agent_internal_secret=f"  {raw_agent}\n", livekit_api_secret=f" {raw_lk} ")
    s2 = Settings(_env_file=None, agent_internal_secret=SecretStr(f"  {raw_agent}\t"), livekit_api_secret=SecretStr(f"\n{raw_lk} "))
    assert s1.agent_internal_secret.get_secret_value() == raw_agent
    assert s2.agent_internal_secret.get_secret_value() == raw_agent
    assert s1.livekit_api_secret.get_secret_value() == raw_lk
    assert s2.livekit_api_secret.get_secret_value() == raw_lk
    assert raw_agent not in repr(s1) and raw_agent not in str(s1)
    assert raw_lk not in repr(s1) and raw_lk not in str(s1)


def test_prod_refuses_bad_agent_internal_secret() -> None:
    """Verify production startup refuses empty, placeholder, too_short, and matches_livekit_secret."""
    from cryptography.fernet import Fernet
    from pydantic import ValidationError

    base = {
        "app_env": "production",
        "session_secrets": ["s" * 40],
        "token_encryption_keys": [Fernet.generate_key().decode()],
        "livekit_api_key": "prodkey",
        "livekit_api_secret": "prod-livekit-secret-value-0123456789",
        "database_url": "postgresql://prod:prodpass@db.example.com:5432/voicefood",
    }
    for bad_val, expected_tag in (
        ("", "empty"),
        ("change-me-please", "placeholder"),
        ("too-short-unique-chars-123", "too_short"),
        ("prod-livekit-secret-value-0123456789", "matches_livekit_secret"),
    ):
        with pytest.raises(ValidationError, match=expected_tag):
            Settings(_env_file=None, **{**base, "agent_internal_secret": bad_val})


def test_check_env_ignores_shell_livekit_secret(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """check_env.py must read LIVEKIT_API_SECRET from --file, not from os.environ."""
    import importlib.util as ilu

    from cryptography.fernet import Fernet

    spec = ilu.spec_from_file_location("check_env_mod", REPO_ROOT / "scripts" / "check_env.py")
    assert spec is not None and spec.loader is not None
    check_env = ilu.module_from_spec(spec)
    spec.loader.exec_module(check_env)

    # Shell has a different value than the file; file's AGENT_INTERNAL_SECRET matches file's LIVEKIT_API_SECRET
    monkeypatch.setenv("LIVEKIT_API_SECRET", "shell-secret-different-from-file-012345")
    env_file = tmp_path / ".env.prod"
    env_file.write_text(
        "\n".join(
            [
                "APP_ENV=production",
                "ORDERING_MODE=disabled",
                "SWIGGY_LIVE_ENABLED=false",
                f"SESSION_SECRETS={json.dumps(['s' * 40])}",
                f"TOKEN_ENCRYPTION_KEYS={json.dumps([Fernet.generate_key().decode()])}",
                "LIVEKIT_API_KEY=prodkey",
                "LIVEKIT_API_SECRET=file-livekit-secret-value-0123456789",
                "AGENT_INTERNAL_SECRET=file-livekit-secret-value-0123456789",
                "DATABASE_URL=postgresql://prod:prodpass@db.example.com:5432/voicefood",
            ]
        ),
        encoding="utf-8",
    )
    results = {r: (ok, msg) for r, ok, msg in check_env.check_env_dict(check_env.parse_env_file(env_file), profile="production")}
    assert results["prod_agent_internal_secret"][0] is False
    assert "matches_livekit_secret" in results["prod_agent_internal_secret"][1]
