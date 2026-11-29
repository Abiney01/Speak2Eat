"""Application settings loaded from environment variables."""

from pydantic_settings import BaseSettings, SettingsConfigDict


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

    # Safety
    ordering_enabled: bool = False
    token_encryption_key: str = ""


settings = Settings()
