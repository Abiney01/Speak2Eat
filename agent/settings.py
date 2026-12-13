"""Voice agent settings loaded lazily from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache

from pydantic import SecretStr

from env import (
    LIVE_PROVIDER_AVAILABLE,
    AppEnv,
    OrderingMode,
    _warn_once,
    agent_internal_secret_failures,
    is_truthy_flag,
    is_valid_app_env,
    live_guard_failures,
    parse_app_env,
    parse_ordering_mode,
)

DEFAULT_DEV_LIVEKIT_SECRETS = {"secret", ""}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        return default


@dataclass(frozen=True)
class AgentSettings:
    """Configuration settings for the Speak2Eat voice agent."""

    app_env_raw: str
    app_env: AppEnv
    is_dev: bool
    ordering_mode_raw: str
    ordering_mode: OrderingMode
    swiggy_live_enabled: bool
    swiggy_oauth_client_id: str
    swiggy_mcp_food_url: str
    mock_scenario: str
    log_tool_results: bool

    # OpenAI & Embeddings
    openai_api_key: SecretStr
    openai_chat_model: str
    openai_stt_model: str
    openai_embedding_model: str
    embedding_dimensions: int

    # Kokoro TTS
    kokoro_base_url: str
    kokoro_voice: str

    # Session limits & internal backend
    max_session_duration_seconds: int
    session_idle_timeout_seconds: int
    max_turns_per_minute: int
    max_chat_turns_per_minute: int
    max_history_turns: int
    llm_max_output_tokens: int
    max_session_tokens: int
    max_user_daily_tokens: int
    backend_internal_url: str
    livekit_api_secret: SecretStr

    # Latency / filler
    holding_line_threshold_ms: str
    filler_style: str
    agent_internal_secret: SecretStr = field(default_factory=lambda: SecretStr(""))

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "agent_internal_secret",
            SecretStr(self.agent_internal_secret.get_secret_value().strip()),
        )
        object.__setattr__(
            self,
            "livekit_api_secret",
            SecretStr(self.livekit_api_secret.get_secret_value().strip()),
        )

    @classmethod
    def from_env(cls) -> AgentSettings:
        """Build AgentSettings from the current process environment."""
        app_env_raw = os.getenv("APP_ENV", "development")
        app_env = parse_app_env(app_env_raw)
        ordering_mode_raw = os.getenv("ORDERING_MODE", "disabled")
        swiggy_live_enabled = is_truthy_flag(os.getenv("SWIGGY_LIVE_ENABLED", "false"))
        swiggy_oauth_client_id = os.getenv("SWIGGY_OAUTH_CLIENT_ID", "")
        swiggy_mcp_food_url = os.getenv("SWIGGY_MCP_FOOD_URL", "")
        ordering_mode = parse_ordering_mode(
            ordering_mode_raw,
            app_env=app_env,
            swiggy_live_enabled=swiggy_live_enabled,
            swiggy_oauth_client_id=swiggy_oauth_client_id,
            swiggy_mcp_food_url=swiggy_mcp_food_url,
        )
        return cls(
            app_env_raw=app_env_raw,
            app_env=app_env,
            is_dev=(app_env == "development"),
            ordering_mode_raw=ordering_mode_raw,
            ordering_mode=ordering_mode,
            swiggy_live_enabled=swiggy_live_enabled,
            swiggy_oauth_client_id=swiggy_oauth_client_id,
            swiggy_mcp_food_url=swiggy_mcp_food_url,
            mock_scenario=os.getenv("MOCK_SCENARIO", ""),
            log_tool_results=is_truthy_flag(os.getenv("LOG_TOOL_RESULTS", "false")),
            openai_api_key=SecretStr(os.getenv("OPENAI_API_KEY", "").strip()),
            openai_chat_model=os.getenv("OPENAI_CHAT_MODEL", "").strip(),
            openai_stt_model=os.getenv("OPENAI_STT_MODEL", "gpt-transcribe").strip(),
            openai_embedding_model=os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small").strip(),
            embedding_dimensions=_env_int("EMBEDDING_DIMENSIONS", 512),
            kokoro_base_url=os.getenv("KOKORO_BASE_URL", "http://localhost:8880/v1").strip(),
            kokoro_voice=os.getenv("KOKORO_VOICE", "af_alloy").strip(),
            max_session_duration_seconds=_env_int("MAX_SESSION_DURATION_SECONDS", 900),
            session_idle_timeout_seconds=_env_int("SESSION_IDLE_TIMEOUT_SECONDS", 120),
            max_turns_per_minute=_env_int("MAX_TURNS_PER_MINUTE", 12),
            max_chat_turns_per_minute=_env_int("MAX_CHAT_TURNS_PER_MINUTE", 20),
            max_history_turns=_env_int("MAX_HISTORY_TURNS", 12),
            llm_max_output_tokens=_env_int("LLM_MAX_OUTPUT_TOKENS", 300),
            max_session_tokens=_env_int("MAX_SESSION_TOKENS", 16000),
            max_user_daily_tokens=_env_int("MAX_USER_DAILY_TOKENS", 100000),
            backend_internal_url=os.getenv("BACKEND_INTERNAL_URL", "http://localhost:8000").strip().rstrip("/"),
            livekit_api_secret=SecretStr(os.getenv("LIVEKIT_API_SECRET", "secret")),
            agent_internal_secret=SecretStr(os.getenv("AGENT_INTERNAL_SECRET", "")),
            holding_line_threshold_ms=os.getenv("HOLDING_LINE_THRESHOLD_MS", "").strip(),
            filler_style=os.getenv("FILLER_STYLE", "plain").strip().lower(),
        )

    @classmethod
    def _warn_if_unset_in_dev(cls, cfg: AgentSettings) -> None:
        if cfg.is_dev and not cfg.agent_internal_secret.get_secret_value():
            if cfg.ordering_mode == "simulated":
                _warn_once(
                    "agent_internal_secret_unset_sim",
                    "AGENT_INTERNAL_SECRET is unset in simulated mode; orders will not be saved to history.",
                )
            else:
                _warn_once(
                    "agent_internal_secret_unset",
                    "AGENT_INTERNAL_SECRET is unset; internal backend requests will fail.",
                )


@lru_cache(maxsize=1)
def get_agent_settings() -> AgentSettings:
    """Return cached AgentSettings, lazily loaded on first call."""
    cfg = AgentSettings.from_env()
    AgentSettings._warn_if_unset_in_dev(cfg)
    return cfg


def validate_agent_startup_settings(cfg: AgentSettings | None = None) -> None:
    """Refuse to boot in production if dev-only flags, bad modes, or unsafe secrets exist."""
    current = cfg if cfg is not None else get_agent_settings()
    if current.is_dev:
        return

    if not is_valid_app_env(current.app_env_raw):
        raise RuntimeError("Unrecognized APP_ENV; refusing to boot in production.")

    raw_mode = current.ordering_mode_raw.strip().lower()
    if raw_mode not in {"", "disabled"}:
        if raw_mode == "simulated":
            raise RuntimeError("ORDERING_MODE='simulated' is refused in production.")
        if raw_mode == "live":
            failures = live_guard_failures(
                app_env=current.app_env,
                swiggy_live_enabled=current.swiggy_live_enabled,
                swiggy_oauth_client_id=current.swiggy_oauth_client_id,
                swiggy_mcp_food_url=current.swiggy_mcp_food_url,
            )
            if failures:
                raise RuntimeError(
                    f"ORDERING_MODE='live' guard failed for: {', '.join(failures)}."
                )
            if not LIVE_PROVIDER_AVAILABLE:
                raise RuntimeError(
                    "ORDERING_MODE='live' cannot boot: live provider not available in this build."
                )
        else:
            raise RuntimeError("Unrecognized ORDERING_MODE is refused in production.")

    if current.mock_scenario.strip():
        raise RuntimeError("MOCK_SCENARIO is refused in production.")
    if current.log_tool_results:
        raise RuntimeError("LOG_TOOL_RESULTS is refused in production.")
    if current.livekit_api_secret.get_secret_value().strip() in DEFAULT_DEV_LIVEKIT_SECRETS:
        raise RuntimeError(
            "Default LiveKit devkey/secret is forbidden when APP_ENV is not 'development'."
        )
    agent_failures = agent_internal_secret_failures(
        current.agent_internal_secret.get_secret_value(),
        current.livekit_api_secret.get_secret_value(),
    )
    if agent_failures:
        raise RuntimeError(
            f"AGENT_INTERNAL_SECRET invalid ({', '.join(agent_failures)}) in production."
        )
