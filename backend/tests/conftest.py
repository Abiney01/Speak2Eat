"""Shared pytest fixtures for backend tests."""

from collections.abc import Iterator

import pytest

from app.db.account_repositories import (
    InMemoryAddressRepository,
    InMemoryFavoriteRepository,
    InMemoryOrderRepository,
    InMemoryPreferenceRepository,
    InMemoryProviderConnectionRepository,
    set_address_repository,
    set_favorite_repository,
    set_order_repository,
    set_preference_repository,
    set_provider_connection_repository,
)
from app.db.repositories import InMemoryUserRepository, set_user_repository
from app.env import reset_env_warnings
from app.security import daily_budget_store, rate_limiter, session_store
from app.settings import Settings, settings

_DOTENV_ISOLATED_VARS = (
    "ORDERING_MODE",
    "APP_ENV",
    "SWIGGY_LIVE_ENABLED",
    "SWIGGY_MCP_FOOD_URL",
    "SWIGGY_OAUTH_CLIENT_ID",
    "MOCK_SCENARIO",
    "LOG_TOOL_RESULTS",
    "SESSION_SECRET",
    "SESSION_SECRETS",
    "TOKEN_ENCRYPTION_KEY",
    "TOKEN_ENCRYPTION_KEYS",
)


@pytest.fixture(autouse=True)
def _isolate_settings_from_dotenv(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Ensure tests never depend on the developer's local .env file."""
    for var in _DOTENV_ISOLATED_VARS:
        monkeypatch.delenv(var, raising=False)
    reset_env_warnings()
    original = dict(settings.__dict__)
    original_private = dict(settings.__pydantic_private__ or {})
    fresh = Settings(_env_file=None)
    settings.__dict__.update(fresh.__dict__)
    if settings.__pydantic_private__ is not None and fresh.__pydantic_private__ is not None:
        settings.__pydantic_private__.update(fresh.__pydantic_private__)
    try:
        yield
    finally:
        reset_env_warnings()
        settings.__dict__.clear()
        settings.__dict__.update(original)
        if settings.__pydantic_private__ is not None:
            settings.__pydantic_private__.clear()
            settings.__pydantic_private__.update(original_private)


@pytest.fixture(autouse=True)
def _reset_test_state() -> Iterator[None]:
    """Use fresh in-memory repositories and reset limiters for each test."""
    user_repo = InMemoryUserRepository()
    address_repo = InMemoryAddressRepository()
    connection_repo = InMemoryProviderConnectionRepository()
    order_repo = InMemoryOrderRepository()
    preference_repo = InMemoryPreferenceRepository()
    favorite_repo = InMemoryFavoriteRepository()
    set_user_repository(user_repo)
    set_address_repository(address_repo)
    set_provider_connection_repository(connection_repo)
    set_order_repository(order_repo)
    set_preference_repository(preference_repo)
    set_favorite_repository(favorite_repo)
    rate_limiter.reset()
    session_store.reset()
    daily_budget_store.reset()
    yield
    user_repo.reset()
    address_repo.reset()
    connection_repo.reset()
    order_repo.reset()
    preference_repo.reset()
    favorite_repo.reset()
    rate_limiter.reset()
    session_store.reset()
    daily_budget_store.reset()
