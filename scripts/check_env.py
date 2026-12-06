"""Validate a .env file against the active Speak2Eat profile without printing values."""

from __future__ import annotations

import argparse
import base64
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
_ENV_MOD_PATH = REPO_ROOT / "backend" / "app" / "env.py"

_spec = importlib.util.spec_from_file_location("s2e_env", _ENV_MOD_PATH)
assert _spec is not None and _spec.loader is not None
_s2e_env: Any = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_s2e_env)

_BOOL_TRUE = {"1", "true", "yes", "on"}
_BOOL_FALSE = {"0", "false", "no", "off"}
_VALID_BOOLS = _BOOL_TRUE | _BOOL_FALSE
_PLACEHOLDER_MARKERS = ("change-me", "changeme", "replace-me", "your-")
_VITE_SECRET_PATTERN = re.compile(r"^VITE_.*(SECRET|KEY|TOKEN|PASSWORD|CREDENTIAL|AUTH)", re.IGNORECASE)


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines as data without executing or sourcing the file."""
    env: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        val = value.strip()
        # Strip inline comment for unquoted values
        if val and val[0] not in {'"', "'", "["} and " #" in val:
            val = val.split(" #", 1)[0].strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {'"', "'"}:
            val = val[1:-1]
        env[key] = val
    return env


def _parse_secret_list(raw: str) -> list[str]:
    cleaned = raw.strip()
    if not cleaned:
        return []
    if cleaned.startswith("["):
        try:
            loaded = json.loads(cleaned)
            if isinstance(loaded, list):
                return [str(x).strip() for x in loaded if str(x).strip()]
        except json.JSONDecodeError:
            return []
    return [part.strip() for part in cleaned.split(",") if part.strip()]


def _has_placeholder(val: str) -> bool:
    lowered = val.strip().lower()
    return any(marker in lowered for marker in _PLACEHOLDER_MARKERS)


def _is_valid_fernet_key(key: str) -> bool:
    try:
        raw = base64.urlsafe_b64decode(key.encode("utf-8"))
        return len(raw) == 32
    except (ValueError, TypeError):
        return False


def check_env_dict(env: dict[str, str], *, profile: str) -> list[tuple[str, bool, str]]:
    """Return list of (rule_name, passed, detail_with_names_only) for the given profile."""
    results: list[tuple[str, bool, str]] = []

    def _record(rule: str, ok: bool, detail: str) -> None:
        results.append((rule, ok, detail))

    # 1. Leftover ORDERING_ENABLED
    _record(
        "no_ordering_enabled_leftover",
        "ORDERING_ENABLED" not in env,
        "ORDERING_ENABLED must be removed (use ORDERING_MODE)" if "ORDERING_ENABLED" in env else "ORDERING_ENABLED absent",
    )

    # 2. Boolean flag syntax check (must match is_truthy_flag allowlist)
    bad_bools = [
        name
        for name in ("SWIGGY_LIVE_ENABLED", "LOG_TOOL_RESULTS", "TRUSTED_PROXY")
        if name in env and env[name].strip() and env[name].strip().lower() not in _VALID_BOOLS
    ]
    _record(
        "boolean_flag_syntax",
        not bad_bools,
        f"Unrecognized boolean value in: {', '.join(bad_bools)}" if bad_bools else "Boolean flags valid",
    )

    # 3. VITE_ secret-looking names
    bad_vite = sorted(k for k in env if _VITE_SECRET_PATTERN.match(k))
    _record(
        "no_vite_secrets",
        not bad_vite,
        f"Secret-looking VITE_ variable(s): {', '.join(bad_vite)}" if bad_vite else "No secret-looking VITE_ variables",
    )

    raw_app_env = env.get("APP_ENV", "")
    raw_mode = env.get("ORDERING_MODE", "")
    norm_mode = raw_mode.strip().lower()

    if profile == "development":
        env_ok = _s2e_env.is_valid_app_env(raw_app_env) and _s2e_env.parse_app_env(raw_app_env) == "development"
        _record(
            "dev_app_env",
            env_ok,
            "APP_ENV must be unset or 'development'/'dev'" if not env_ok else "APP_ENV is development",
        )
        mode_ok = norm_mode in {"", "disabled", "simulated"}
        _record(
            "dev_ordering_mode",
            mode_ok,
            "ORDERING_MODE must be unset, 'disabled', or 'simulated' in development"
            if not mode_ok
            else "ORDERING_MODE allowed for development",
        )
        dev_agent_secret = env.get("AGENT_INTERNAL_SECRET", "")
        dev_lk_secret = env.get("LIVEKIT_API_SECRET", "")
        dev_agent_failures = _s2e_env.agent_internal_secret_failures(dev_agent_secret, dev_lk_secret)
        if "empty" in dev_agent_failures:
            _record("dev_agent_internal_secret", False, "run init --ensure-secrets")
        elif dev_agent_failures:
            _record(
                "dev_agent_internal_secret",
                False,
                f"AGENT_INTERNAL_SECRET failed: {', '.join(dev_agent_failures)}",
            )
        else:
            _record("dev_agent_internal_secret", True, "AGENT_INTERNAL_SECRET valid")
        return results

    # Production profile rules
    prod_env_ok = bool(raw_app_env.strip()) and _s2e_env.is_valid_app_env(raw_app_env) and _s2e_env.parse_app_env(raw_app_env) == "production"
    _record(
        "prod_app_env",
        prod_env_ok,
        "APP_ENV must be explicitly set to 'production'" if not prod_env_ok else "APP_ENV is production",
    )

    mock_ok = not env.get("MOCK_SCENARIO", "").strip()
    _record(
        "prod_no_mock_scenario",
        mock_ok,
        "MOCK_SCENARIO is forbidden in production" if not mock_ok else "MOCK_SCENARIO unset",
    )

    log_tools_ok = not _s2e_env.is_truthy_flag(env.get("LOG_TOOL_RESULTS", ""))
    _record(
        "prod_no_log_tool_results",
        log_tools_ok,
        "LOG_TOOL_RESULTS is forbidden in production" if not log_tools_ok else "LOG_TOOL_RESULTS disabled",
    )

    if norm_mode in {"", "disabled"}:
        _record("prod_ordering_mode", True, "ORDERING_MODE is disabled")
    elif norm_mode == "simulated":
        _record("prod_ordering_mode", False, "ORDERING_MODE='simulated' is forbidden in production")
    elif norm_mode == "live":
        failures = _s2e_env.live_guard_failures(
            app_env="production",
            swiggy_live_enabled=_s2e_env.is_truthy_flag(env.get("SWIGGY_LIVE_ENABLED", "")),
            swiggy_oauth_client_id=env.get("SWIGGY_OAUTH_CLIENT_ID", ""),
            swiggy_mcp_food_url=env.get("SWIGGY_MCP_FOOD_URL", ""),
        )
        if failures:
            _record("prod_ordering_mode", False, f"ORDERING_MODE='live' guard failed: {', '.join(failures)}")
        elif not _s2e_env.LIVE_PROVIDER_AVAILABLE:
            _record("prod_ordering_mode", False, "ORDERING_MODE='live' unavailable in this build")
        else:
            _record("prod_ordering_mode", True, "ORDERING_MODE='live' guards passed")
    else:
        _record("prod_ordering_mode", False, "Unrecognized ORDERING_MODE in production")

    # Secrets & credentials
    session_secrets = _parse_secret_list(env.get("SESSION_SECRETS", "") or env.get("SESSION_SECRET", ""))
    secrets_ok = bool(session_secrets) and all(len(s) >= 32 and not _has_placeholder(s) for s in session_secrets)
    _record(
        "prod_session_secrets",
        secrets_ok,
        "SESSION_SECRETS missing, placeholder, or < 32 chars" if not secrets_ok else "SESSION_SECRETS valid",
    )

    fernet_keys = _parse_secret_list(env.get("TOKEN_ENCRYPTION_KEYS", "") or env.get("TOKEN_ENCRYPTION_KEY", ""))
    fernet_ok = bool(fernet_keys) and all(not _has_placeholder(k) and _is_valid_fernet_key(k) for k in fernet_keys)
    _record(
        "prod_token_encryption_keys",
        fernet_ok,
        "TOKEN_ENCRYPTION_KEYS missing, placeholder, or invalid Fernet key"
        if not fernet_ok
        else "TOKEN_ENCRYPTION_KEYS valid",
    )

    lk_key = env.get("LIVEKIT_API_KEY", "").strip()
    lk_secret = env.get("LIVEKIT_API_SECRET", "").strip()
    lk_ok = bool(lk_key) and bool(lk_secret) and lk_key != "devkey" and lk_secret != "secret" and not _has_placeholder(lk_key) and not _has_placeholder(lk_secret)
    _record(
        "prod_livekit_credentials",
        lk_ok,
        "LIVEKIT_API_KEY / LIVEKIT_API_SECRET missing, default, or placeholder"
        if not lk_ok
        else "LiveKit credentials set",
    )

    agent_secret = env.get("AGENT_INTERNAL_SECRET", "")
    agent_failures = _s2e_env.agent_internal_secret_failures(agent_secret, lk_secret)
    _record(
        "prod_agent_internal_secret",
        not agent_failures,
        f"AGENT_INTERNAL_SECRET failed: {', '.join(agent_failures)}"
        if agent_failures
        else "AGENT_INTERNAL_SECRET valid",
    )

    db_url = env.get("DATABASE_URL", "").strip()
    db_ok = bool(db_url) and "://app:app@" not in db_url and not _has_placeholder(db_url)
    _record(
        "prod_database_url",
        db_ok,
        "DATABASE_URL missing, default, or placeholder" if not db_ok else "DATABASE_URL non-default",
    )

    placeholder_vars = sorted(k for k, v in env.items() if _has_placeholder(v))
    _record(
        "prod_no_placeholders",
        not placeholder_vars,
        f"Placeholder value in: {', '.join(placeholder_vars)}" if placeholder_vars else "No placeholders",
    )

    return results


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for validating an env file against development or production profile."""
    parser = argparse.ArgumentParser(description="Validate .env against Speak2Eat profile.")
    parser.add_argument(
        "--profile",
        choices=("development", "production"),
        default="development",
        help="Target profile (default: development).",
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=REPO_ROOT / ".env",
        help="Path to env file (default: .env at repo root).",
    )
    args = parser.parse_args(argv)

    if not args.file.is_file():
        print(f"[FAIL] env_file_exists: {args.file.name} not found", file=sys.stderr)
        return 1

    env = parse_env_file(args.file)
    checks = check_env_dict(env, profile=args.profile)
    failed = False
    for rule, ok, detail in checks:
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {rule}: {detail}")
        if not ok:
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
