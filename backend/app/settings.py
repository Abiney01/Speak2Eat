"""Application settings loaded from environment variables."""

from cryptography.fernet import Fernet
from pydantic import (
    AliasChoices,
    Field,
    PrivateAttr,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.env import (
    LIVE_PROVIDER_AVAILABLE,
    MIN_SECRET_LENGTH,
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

MIN_SESSION_SECRET_LENGTH = MIN_SECRET_LENGTH
DEFAULT_DEV_POSTGRES_PASSWORDS = {"app", "postgres", ""}
DEFAULT_DEV_LIVEKIT_KEYS = {"devkey", ""}
DEFAULT_DEV_LIVEKIT_SECRETS = {"secret", ""}


def _parse_secret_list(items: list[str], raw_csv: str) -> list[str]:
    """Return stripped non-empty secrets from a list or comma-separated string."""
    parsed = [item.strip() for item in items if item.strip()]
    if not parsed and raw_csv.strip():
        parsed = [part.strip() for part in raw_csv.split(",") if part.strip()]
    return parsed


class Settings(BaseSettings):
    """Configuration settings for the Speak2Eat backend."""

    model_config = SettingsConfigDict(
        env_file="../.env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # LiveKit
    livekit_url: str = "ws://localhost:7880"
    livekit_api_key: str = "devkey"
    livekit_api_secret: SecretStr = SecretStr("secret")
    agent_internal_secret: SecretStr = Field(default=SecretStr(""), alias="AGENT_INTERNAL_SECRET")

    # Data
    database_url: str = "postgresql://app:app@localhost:5432/voicefood"
    redis_url: str = "redis://localhost:6379/0"

    # Swiggy MCP
    swiggy_mcp_food_url: str = ""
    swiggy_oauth_client_id: str = ""
    swiggy_oauth_redirect_uri: str = "http://localhost:8000/auth/swiggy/callback"
    swiggy_live_enabled: str = "false"

    # Safety & Auth
    app_env_raw: str = Field(
        default="development",
        validation_alias=AliasChoices("APP_ENV", "app_env_raw", "app_env"),
    )
    ordering_mode_raw: str = Field(
        default="disabled",
        validation_alias=AliasChoices("ORDERING_MODE", "ordering_mode_raw", "ordering_mode"),
    )
    # Startup validation only — backend behavior must never read these flags.
    mock_scenario: str = ""

    # Header insight LLM wording (optional; falls back to templates when unset)
    openai_api_key: SecretStr = SecretStr("")
    header_insight_model: str = "gpt-4o-mini"
    header_insight_timeout_seconds: float = 3.0
    header_insight_max_tokens: int = 80
    header_insight_cache_ttl_seconds: int = 3600
    header_insight_fallback_ttl_seconds: int = 300

    token_encryption_key: str = ""
    token_encryption_keys: list[str] = []
    session_secret: str = ""
    session_secrets: list[str] = []
    session_ttl_seconds: int = 604800
    argon2_time_cost: int = 3
    argon2_memory_cost: int = 65536
    argon2_parallelism: int = 1
    trusted_proxy: bool = False
    login_ip_rate_limit: int = 100
    login_ip_rate_window_seconds: int = 300
    login_email_rate_limit: int = 20
    login_email_rate_window_seconds: int = 300
    register_ip_rate_limit: int = 50
    register_ip_rate_window_seconds: int = 3600
    max_concurrent_sessions: int = 100
    max_concurrent_sessions_per_user: int = 5
    max_session_duration_seconds: int = 1800
    max_user_daily_tokens: int = 100000
    livekit_token_ttl_seconds: int = 900
    livekit_token_rate_limit: int = 100
    livekit_token_rate_window_seconds: int = 60
    livekit_ip_rate_limit: int = 200
    livekit_ip_rate_window_seconds: int = 60
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    _parsed_app_env: AppEnv = PrivateAttr(default="development")
    _parsed_ordering_mode: OrderingMode = PrivateAttr(default="disabled")

    def _reparse(self) -> None:
        self._parsed_app_env = parse_app_env(self.app_env_raw)
        self._parsed_ordering_mode = parse_ordering_mode(
            self.ordering_mode_raw,
            app_env=self._parsed_app_env,
            swiggy_live_enabled=self.is_swiggy_live_enabled,
            swiggy_oauth_client_id=self.swiggy_oauth_client_id,
            swiggy_mcp_food_url=self.swiggy_mcp_food_url,
        )

    @property
    def app_env(self) -> AppEnv:
        """Return the parsed environment ('development' or 'production')."""
        return self._parsed_app_env

    @app_env.setter
    def app_env(self, value: str) -> None:
        # Test-only setter: writes the raw field and re-runs the canonical parse path.
        self.app_env_raw = value
        self._reparse()

    @property
    def is_dev(self) -> bool:
        """Return True when running in the development profile."""
        return self._parsed_app_env == "development"

    @property
    def ordering_mode(self) -> OrderingMode:
        """Return the parsed, guarded ordering mode."""
        return self._parsed_ordering_mode

    @ordering_mode.setter
    def ordering_mode(self, value: str) -> None:
        # Test-only setter: writes the raw field and re-runs the canonical parse path.
        self.ordering_mode_raw = value
        self._reparse()

    @property
    def is_swiggy_live_enabled(self) -> bool:
        """Return True when SWIGGY_LIVE_ENABLED is truthy."""
        return is_truthy_flag(self.swiggy_live_enabled)

    @field_validator("agent_internal_secret", "livekit_api_secret", mode="before")
    @classmethod
    def _strip_secret_field(cls, value: object) -> object:
        """Strip whitespace from secret strings or SecretStr inputs on load."""
        if isinstance(value, SecretStr):
            return SecretStr(value.get_secret_value().strip())
        if isinstance(value, str):
            return value.strip()
        return value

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
        return _parse_secret_list(self.session_secrets, self.session_secret)

    def get_token_encryption_keys(self) -> list[str]:
        """Return ordered Fernet keys (first encrypts, all decrypt)."""
        return _parse_secret_list(self.token_encryption_keys, self.token_encryption_key)

    @model_validator(mode="after")
    def _parse_and_validate(self) -> "Settings":
        """Parse environment/mode once and enforce non-dev secret requirements."""
        self._reparse()
        if self.is_dev and not self.agent_internal_secret.get_secret_value():
            _warn_once(
                "agent_internal_secret_unset",
                "AGENT_INTERNAL_SECRET is unset; internal endpoints will reject requests.",
            )
        self._validate_non_dev_secrets()
        return self

    def _validate_non_dev_secrets(self) -> "Settings":
        """Fail closed in non-dev when secrets, Fernet keys, or default credentials are unsafe."""
        if self.is_dev:
            return self

        if not is_valid_app_env(self.app_env_raw):
            raise ValueError(
                "Unrecognized APP_ENV; failed closed to 'production' and requires valid production secrets."
            )

        session_secrets = self.get_session_secrets()
        if not session_secrets or any(
            len(s) < MIN_SESSION_SECRET_LENGTH for s in session_secrets
        ):
            raise ValueError(
                f"SESSION_SECRET(S) must be set and at least {MIN_SESSION_SECRET_LENGTH} "
                "characters when APP_ENV is not 'development'."
            )

        fernet_keys = self.get_token_encryption_keys()
        if not fernet_keys:
            raise ValueError(
                "TOKEN_ENCRYPTION_KEYS must be set when APP_ENV is not 'development'."
            )
        for key in fernet_keys:
            try:
                Fernet(key.encode("utf-8"))
            except Exception as exc:
                raise ValueError("Invalid Fernet key in TOKEN_ENCRYPTION_KEYS.") from exc

        if (
            self.livekit_api_key.strip() in DEFAULT_DEV_LIVEKIT_KEYS
            or self.livekit_api_secret.get_secret_value().strip() in DEFAULT_DEV_LIVEKIT_SECRETS
        ):
            raise ValueError(
                "Default LiveKit devkey/secret is forbidden when APP_ENV is not 'development'."
            )

        agent_failures = agent_internal_secret_failures(
            self.agent_internal_secret.get_secret_value(),
            self.livekit_api_secret.get_secret_value(),
        )
        if agent_failures:
            raise ValueError(
                f"AGENT_INTERNAL_SECRET invalid ({', '.join(agent_failures)}) when APP_ENV is not 'development'."
            )

        if "://app:app@" in self.database_url:
            raise ValueError(
                "Default database credentials are forbidden when APP_ENV is not 'development'."
            )

        return self

    def validate_production_startup(self) -> None:
        """Refuse to boot in production if dev-only flags, bad modes, or unsafe secrets exist."""
        if self.is_dev:
            return

        if not is_valid_app_env(self.app_env_raw):
            raise RuntimeError("Unrecognized APP_ENV; refusing to boot in production.")

        raw_mode = self.ordering_mode_raw.strip().lower()
        if raw_mode not in {"", "disabled"}:
            if raw_mode == "simulated":
                raise RuntimeError("ORDERING_MODE='simulated' is refused in production.")
            if raw_mode == "live":
                failures = live_guard_failures(
                    app_env=self.app_env,
                    swiggy_live_enabled=self.is_swiggy_live_enabled,
                    swiggy_oauth_client_id=self.swiggy_oauth_client_id,
                    swiggy_mcp_food_url=self.swiggy_mcp_food_url,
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

        if self.mock_scenario.strip():
            raise RuntimeError("MOCK_SCENARIO is refused in production.")

        try:
            self._validate_non_dev_secrets()
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc


settings = Settings()
