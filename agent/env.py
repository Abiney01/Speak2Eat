# MIRROR FILE: This file mirrors backend/app/env.py. Keep everything after this header identical.
"""Canonical environment, ordering-mode, and live-URL parsing."""

import ipaddress
import logging
from typing import Literal
from urllib.parse import urlparse

logger = logging.getLogger("speak2eat.env")

AppEnv = Literal["development", "production"]
OrderingMode = Literal["disabled", "simulated", "live"]

_TRUTHY_VALUES = {"1", "true", "yes", "on"}
_ORDERING_MODE_MAP: dict[str, OrderingMode] = {
    "disabled": "disabled",
    "simulated": "simulated",
    "live": "live",
}
_DISALLOWED_HOST_SUFFIXES = (".local", ".localhost", ".internal", ".localdomain")
_WARNED_KEYS: set[str] = set()
LIVE_PROVIDER_AVAILABLE = False


def reset_env_warnings() -> None:
    """Clear deduplicated env warning state (for tests)."""
    _WARNED_KEYS.clear()


def _warn_once(key: str, message: str) -> None:
    if key not in _WARNED_KEYS:
        _WARNED_KEYS.add(key)
        logger.warning(message)


def is_truthy_flag(value: object) -> bool:
    """Parse a boolean env flag identically across backend and agent."""
    return isinstance(value, str) and value.strip().lower() in _TRUTHY_VALUES


def is_valid_app_env(raw: object) -> bool:
    """Return True if raw APP_ENV is unset/empty or a recognized environment alias."""
    if raw is None:
        return True
    if not isinstance(raw, str):
        return False
    return raw.strip().lower() in {"", "dev", "development", "prod", "production"}


def parse_app_env(raw: object) -> AppEnv:
    """Parse APP_ENV; accept dev/development and prod/production; fail closed to production."""
    if raw is None:
        return "development"
    if not isinstance(raw, str):
        _warn_once("app_env_invalid", "Unrecognized APP_ENV; failing closed to 'production'.")
        return "production"
    cleaned = raw.strip().lower()
    if cleaned in {"", "dev", "development"}:
        return "development"
    if cleaned in {"prod", "production"}:
        return "production"
    _warn_once("app_env_invalid", "Unrecognized APP_ENV; failing closed to 'production'.")
    return "production"


def is_disallowed_live_url(url: str) -> bool:
    """Require https and reject credentials, zone IDs, single-label, local, and non-global IPs."""
    cleaned = url.strip()
    if not cleaned:
        return True
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        return True
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return True
    if "%" in parsed.netloc:
        return True
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or "%" in host:
        return True
    if "simulator" in host or any(host.endswith(suffix) for suffix in _DISALLOWED_HOST_SUFFIXES):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if all(ch.isdigit() or ch == "." for ch in host):
            return True
        return "." not in host
    ip_to_check = ip.ipv4_mapped if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None else ip
    return not ip_to_check.is_global


def live_guard_failures(
    *,
    app_env: AppEnv,
    swiggy_live_enabled: bool,
    swiggy_oauth_client_id: str,
    swiggy_mcp_food_url: str,
) -> list[str]:
    """Return names of failing live-ordering guards (names only, no values)."""
    failures: list[str] = []
    if app_env != "production":
        failures.append("APP_ENV")
    if not swiggy_live_enabled:
        failures.append("SWIGGY_LIVE_ENABLED")
    if not swiggy_oauth_client_id.strip():
        failures.append("SWIGGY_OAUTH_CLIENT_ID")
    if not swiggy_mcp_food_url.strip() or is_disallowed_live_url(swiggy_mcp_food_url):
        failures.append("SWIGGY_MCP_FOOD_URL")
    return failures


def parse_ordering_mode(
    raw_mode: object,
    *,
    app_env: AppEnv,
    swiggy_live_enabled: bool = False,
    swiggy_oauth_client_id: str = "",
    swiggy_mcp_food_url: str = "",
) -> OrderingMode:
    """Parse ORDERING_MODE from raw input and pre-parsed app_env/bools; fail closed to disabled."""
    if raw_mode is None or (isinstance(raw_mode, str) and not raw_mode.strip()):
        return "disabled"
    if not isinstance(raw_mode, str):
        _warn_once("ordering_mode_invalid", "Unrecognized ORDERING_MODE; failing closed to 'disabled'.")
        return "disabled"
    mode = _ORDERING_MODE_MAP.get(raw_mode.strip().lower())
    if mode is None:
        _warn_once("ordering_mode_invalid", "Unrecognized ORDERING_MODE; failing closed to 'disabled'.")
        return "disabled"
    if mode == "simulated" and app_env != "development":
        _warn_once(
            "ordering_mode_sim_prod",
            "ORDERING_MODE is not allowed in production; failing closed to 'disabled'.",
        )
        return "disabled"
    if mode == "live" and live_guard_failures(
        app_env=app_env,
        swiggy_live_enabled=swiggy_live_enabled,
        swiggy_oauth_client_id=swiggy_oauth_client_id,
        swiggy_mcp_food_url=swiggy_mcp_food_url,
    ):
        _warn_once(
            "ordering_mode_live_guard",
            "ORDERING_MODE live guard failed; failing closed to 'disabled'.",
        )
        return "disabled"
    return mode


def provider_label_for(app_env: AppEnv, ordering_mode: OrderingMode) -> str:
    """Return the canonical provider label for (app_env, ordering_mode) without secrets."""
    if app_env == "production":
        return "swiggy" if ordering_mode == "live" else "disabled"
    return "mock"


MIN_SECRET_LENGTH = 32
_PLACEHOLDER_EXACT = frozenset({"change-me", "changeme", "replace-me", "placeholder", "secret"})
_PLACEHOLDER_PREFIXES = ("change-me-", "changeme-", "replace-me-", "placeholder-", "your-")


def is_placeholder_secret(value: str) -> bool:
    """Return True if value matches a known placeholder (whole/prefix) or has low entropy."""
    lowered = value.strip().lower()
    if not lowered:
        return True
    if lowered in _PLACEHOLDER_EXACT or any(lowered.startswith(p) for p in _PLACEHOLDER_PREFIXES):
        return True
    return len(set(lowered)) < 8


def agent_internal_secret_failures(agent_secret: str, livekit_secret: str) -> list[str]:
    """Return validation failure names for AGENT_INTERNAL_SECRET (names only, no values)."""
    failures: list[str] = []
    cleaned = agent_secret.strip()
    if not cleaned:
        failures.append("empty")
        return failures
    if is_placeholder_secret(cleaned):
        failures.append("placeholder")
    if len(cleaned) < MIN_SECRET_LENGTH:
        failures.append("too_short")
    if livekit_secret.strip() and cleaned == livekit_secret.strip():
        failures.append("matches_livekit_secret")
    return failures
