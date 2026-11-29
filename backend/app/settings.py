"""Application settings loaded from environment variables."""

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_SESSION_SECRET_LENGTH = 32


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
    ordering_enabled: bool = False
    token_encryption_key: str = ""
    session_secret: str = ""
    session_ttl_seconds: int = 3600
    trusted_proxy: bool = False
    auth_ip_rate_limit: int = 20
    auth_ip_rate_window_seconds: int = 60
    session_creation_hourly_limit_per_ip: int = 15
    max_concurrent_sessions: int = 20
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

    @model_validator(mode="after")
    def _validate_non_dev_secrets(self) -> "Settings":
        """Fail closed when APP_ENV is not dev and SESSION_SECRET is unset or too short."""
        if (
            self.app_env.strip().lower() != "dev"
            and len(self.session_secret.strip()) < MIN_SESSION_SECRET_LENGTH
        ):
                raise ValueError(
                    f"SESSION_SECRET must be at least {MIN_SESSION_SECRET_LENGTH} "
                    "characters when APP_ENV is not 'dev'."
                )
        return self


settings = Settings()
