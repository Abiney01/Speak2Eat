"""Application settings loaded from environment variables."""

import warnings
from typing import Literal
from urllib.parse import urlparse

from cryptography.fernet import Fernet
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_SESSION_SECRET_LENGTH = 32
DEFAULT_DEV_POSTGRES_PASSWORDS = {"app", "postgres", ""}
DEFAULT_DEV_LIVEKIT_KEYS = {"devkey", ""}
DEFAULT_DEV_LIVEKIT_SECRETS = {"secret", ""}
DISALLOWED_LIVE_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _normalized_app_env(app_env: str) -> str:
    """Return normalized lowercase APP_ENV string."""
    return app_env.strip().lower()


def _is_disallowed_live_url(url: str) -> bool:
    """Return True if URL is empty, points to localhost/loopback, or mentions simulator."""
    cleaned = url.strip().lower()
    if not cleaned:
        return True
    if "simulator" in cleaned:
        return True
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if host in DISALLOWED_LIVE_HOSTS:
        return True
    return any(h in cleaned for h in ("localhost", "127.0.0.1"))


class Settings(BaseSettings):
    """Configuration settings for the Speak2Eat backend."""

    model_config = SettingsConfigDict(
        env_file="../.env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # OpenAI
    openai_api_key: str = ""
    openai_chat_model: str = ""
    openai_stt_model: str = "gpt-transcribe"
    openai_embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 512

    # LiveKit
    livekit_url: str = "ws://localhost:7880"
    livekit_api_key: str = "devkey"
    livekit_api_secret: str = "secret"

    # Kokoro
    kokoro_base_url: str = "http://localhost:8880/v1"
    kokoro_voice: str = "af_alloy"

    # Data
    database_url: str = "postgresql://app:app@localhost:5432/voicefood"
    redis_url: str = "redis://localhost:6379/0"

    # Swiggy MCP
    swiggy_mcp_food_url: str = ""
    swiggy_oauth_client_id: str = ""
    swiggy_oauth_redirect_uri: str = "http://localhost:8000/auth/swiggy/callback"

    # Safety & Auth
    app_env: str = "dev"
    ordering_mode: Literal["disabled", "simulated", "live"] = "disabled"
    ordering_enabled: bool | None = None
    swiggy_live_enabled: bool = False
    token_encryption_key: str = ""
    token_encryption_keys: list[str] = []
    session_secret: str = ""
    session_secrets: list[str] = []
    transcript_retention_days: int = 0
    session_ttl_seconds: int = 604800
    argon2_time_cost: int = 3
    argon2_memory_cost: int = 65536
    argon2_parallelism: int = 1
    trusted_proxy: bool = False
    auth_ip_rate_limit: int = 20
    auth_ip_rate_window_seconds: int = 60
    login_ip_rate_limit: int = 20
    login_ip_rate_window_seconds: int = 300
    login_email_rate_limit: int = 5
    login_email_rate_window_seconds: int = 300
    register_ip_rate_limit: int = 10
    register_ip_rate_window_seconds: int = 3600
    # Raised from 15 to 60 to avoid blocking shared mobile CGNAT/NAT IP addresses.
    session_creation_hourly_limit_per_ip: int = 60
    max_concurrent_sessions: int = 20
    max_concurrent_sessions_per_user: int = 2
    max_session_duration_seconds: int = 900
    session_idle_timeout_seconds: int = 120
    max_turns_per_minute: int = 12
    max_history_turns: int = 12
    llm_max_output_tokens: int = 300
    max_session_tokens: int = 16000
    max_user_daily_tokens: int = 100000
    livekit_token_ttl_seconds: int = 300
    livekit_token_rate_limit: int = 10
    livekit_token_rate_window_seconds: int = 60
    livekit_ip_rate_limit: int = 20
    livekit_ip_rate_window_seconds: int = 60
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    @field_validator("cors_origins")
    @classmethod
    def _validate_cors_origins(cls, origins: list[str]) -> list[str]:
        """Reject wildcard origins because allow_credentials=True requires explicit origins."""
        cleaned = [origin.strip() for origin in origins if origin.strip()]
        if not cleaned or "*" in cleaned:
            raise ValueError("CORS_ORIGINS must be explicit origins and must not contain '*'.")
        return cleaned

    def get_session_secrets(self) -> list[str]:
        """Return ordered session secrets (first signs, all verify during rollover)."""
        secrets_list = [s.strip() for s in self.session_secrets if s.strip()]
        if not secrets_list and self.session_secret.strip():
            secrets_list = [
                part.strip()
                for part in self.session_secret.split(",")
                if part.strip()
            ]
        return secrets_list

    def get_token_encryption_keys(self) -> list[str]:
        """Return ordered Fernet keys (first encrypts, all decrypt)."""
        keys = [k.strip() for k in self.token_encryption_keys if k.strip()]
        if not keys and self.token_encryption_key.strip():
            keys = [
                part.strip()
                for part in self.token_encryption_key.split(",")
                if part.strip()
            ]
        return keys

    @field_validator("ordering_mode", mode="before")
    @classmethod
    def _normalize_ordering_mode(cls, value: object) -> str:
        """Normalize ORDERING_MODE to lowercase and validate allowed values."""
        if not isinstance(value, str):
            raise ValueError("ORDERING_MODE must be one of: disabled, simulated, live.")
        normalized = value.strip().lower()
        if normalized not in {"disabled", "simulated", "live"}:
            raise ValueError("ORDERING_MODE must be one of: disabled, simulated, live.")
        return normalized

    @model_validator(mode="after")
    def _validate_ordering_mode(self) -> "Settings":
        """Handle deprecated ORDERING_ENABLED alias and guard ORDERING_MODE=live."""
        if self.ordering_enabled is True:
            raise ValueError(
                "ORDERING_ENABLED is deprecated and cannot be set to true. "
                "Use ORDERING_MODE=simulated or ORDERING_MODE=live instead."
            )
        if self.ordering_enabled is False:
            if "ordering_mode" in self.model_fields_set and self.ordering_mode != "disabled":
                raise ValueError(
                    f"Conflicting settings: ORDERING_ENABLED=false conflicts with "
                    f"ORDERING_MODE='{self.ordering_mode}'. Remove ORDERING_ENABLED."
                )
            warnings.warn(
                "ORDERING_ENABLED is deprecated; use ORDERING_MODE=disabled instead.",
                DeprecationWarning,
                stacklevel=2,
            )

        if self.ordering_mode == "live":
            if _normalized_app_env(self.app_env) != "production":
                raise ValueError(
                    "ORDERING_MODE='live' requires APP_ENV='production'."
                )
            if not self.swiggy_live_enabled:
                raise ValueError(
                    "ORDERING_MODE='live' requires SWIGGY_LIVE_ENABLED=true."
                )
            if not self.swiggy_oauth_client_id.strip() or not self.swiggy_mcp_food_url.strip():
                raise ValueError(
                    "ORDERING_MODE='live' requires non-empty SWIGGY_OAUTH_CLIENT_ID and SWIGGY_MCP_FOOD_URL."
                )
            if _is_disallowed_live_url(self.swiggy_mcp_food_url):
                raise ValueError(
                    "ORDERING_MODE='live' cannot use a localhost, 127.0.0.1, or simulator SWIGGY_MCP_FOOD_URL."
                )

        return self

    @model_validator(mode="after")
    def _validate_non_dev_secrets(self) -> "Settings":
        """Fail closed in non-dev when secrets, Fernet keys, or default credentials are unsafe."""
        if _normalized_app_env(self.app_env) == "dev":
            return self

        session_secrets = self.get_session_secrets()
        if not session_secrets or any(
            len(s) < MIN_SESSION_SECRET_LENGTH for s in session_secrets
        ):
            raise ValueError(
                f"SESSION_SECRET(S) must be set and at least {MIN_SESSION_SECRET_LENGTH} "
                "characters when APP_ENV is not 'dev'."
            )

        fernet_keys = self.get_token_encryption_keys()
        if not fernet_keys:
            raise ValueError(
                "TOKEN_ENCRYPTION_KEYS must be set when APP_ENV is not 'dev'."
            )
        for key in fernet_keys:
            try:
                Fernet(key.encode("utf-8"))
            except Exception as exc:
                raise ValueError("Invalid Fernet key in TOKEN_ENCRYPTION_KEYS.") from exc

        if (
            self.livekit_api_key.strip() in DEFAULT_DEV_LIVEKIT_KEYS
            or self.livekit_api_secret.strip() in DEFAULT_DEV_LIVEKIT_SECRETS
        ):
            raise ValueError(
                "Default LiveKit devkey/secret is forbidden when APP_ENV is not 'dev'."
            )

        if "://app:app@" in self.database_url:
            raise ValueError(
                "Default database credentials are forbidden when APP_ENV is not 'dev'."
            )

        return self


settings = Settings()
