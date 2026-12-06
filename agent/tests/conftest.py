"""Shared pytest fixtures for agent tests."""

from collections.abc import Iterator

import pytest

from env import reset_env_warnings
from settings import get_agent_settings

_ISOLATED_ENV_VARS = (
    "APP_ENV",
    "ORDERING_MODE",
    "SWIGGY_LIVE_ENABLED",
    "SWIGGY_MCP_FOOD_URL",
    "SWIGGY_OAUTH_CLIENT_ID",
    "MOCK_SCENARIO",
    "LOG_TOOL_RESULTS",
    "FILLER_STYLE",
    "HOLDING_LINE_THRESHOLD_MS",
    "OPENAI_API_KEY",
    "OPENAI_CHAT_MODEL",
    "OPENAI_STT_MODEL",
    "KOKORO_BASE_URL",
    "KOKORO_VOICE",
)


@pytest.fixture(autouse=True)
def _isolate_agent_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Clear AgentSettings cache and developer .env overrides around every test."""
    for var in _ISOLATED_ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    get_agent_settings.cache_clear()
    reset_env_warnings()
    try:
        yield
    finally:
        get_agent_settings.cache_clear()
        reset_env_warnings()
