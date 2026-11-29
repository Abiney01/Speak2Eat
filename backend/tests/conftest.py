"""Shared pytest fixtures for backend tests."""

from collections.abc import Iterator

import pytest

from app.db.repositories import InMemoryUserRepository, set_user_repository
from app.security import daily_budget_store, rate_limiter, session_store


@pytest.fixture(autouse=True)
def _reset_test_state() -> Iterator[None]:
    """Use a fresh in-memory user repo and reset limiters for each test."""
    repo = InMemoryUserRepository()
    set_user_repository(repo)
    rate_limiter.reset()
    session_store.reset()
    daily_budget_store.reset()
    yield
    repo.reset()
    rate_limiter.reset()
    session_store.reset()
    daily_budget_store.reset()
