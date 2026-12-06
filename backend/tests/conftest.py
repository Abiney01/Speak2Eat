"""Shared pytest fixtures for backend tests."""

from collections.abc import Iterator

import pytest

from app.db.account_repositories import (
    InMemoryAddressRepository,
    InMemoryOrderRepository,
    InMemoryPreferenceRepository,
    InMemoryProviderConnectionRepository,
    set_address_repository,
    set_order_repository,
    set_preference_repository,
    set_provider_connection_repository,
)
from app.db.repositories import InMemoryUserRepository, set_user_repository
from app.security import daily_budget_store, rate_limiter, session_store


@pytest.fixture(autouse=True)
def _reset_test_state() -> Iterator[None]:
    """Use fresh in-memory repositories and reset limiters for each test."""
    user_repo = InMemoryUserRepository()
    address_repo = InMemoryAddressRepository()
    connection_repo = InMemoryProviderConnectionRepository()
    order_repo = InMemoryOrderRepository()
    preference_repo = InMemoryPreferenceRepository()
    set_user_repository(user_repo)
    set_address_repository(address_repo)
    set_provider_connection_repository(connection_repo)
    set_order_repository(order_repo)
    set_preference_repository(preference_repo)
    rate_limiter.reset()
    session_store.reset()
    daily_budget_store.reset()
    yield
    user_repo.reset()
    address_repo.reset()
    connection_repo.reset()
    order_repo.reset()
    preference_repo.reset()
    rate_limiter.reset()
    session_store.reset()
    daily_budget_store.reset()
