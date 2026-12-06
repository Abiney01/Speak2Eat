"""Shared security helpers: client IP, CSRF, Redis-backed limiters, session & budget stores."""

import redis

from app.security.budget import DailyBudgetStore, daily_budget_store
from app.security.http import (
    CSRF_HEADER_NAME,
    get_client_ip,
    require_csrf_protection,
)
from app.security.rate_limit import (
    FallbackRateLimiter,
    InMemorySlidingWindowRateLimiter,
    RateLimiterBackend,
    RedisSlidingWindowRateLimiter,
    create_redis_client,
    logger,
    rate_limiter,
)
from app.security.sessions import (
    ConcurrentSessionStore,
    FallbackConcurrentSessionStore,
    InMemoryConcurrentSessionStore,
    RedisConcurrentSessionStore,
    session_store,
)


def clear_user_redis_keys(user_id: str, email: str) -> None:
    """Remove all Redis and in-memory rate/session/budget keys for a deleted user."""
    # Clear in-memory fallback entries
    if isinstance(rate_limiter, FallbackRateLimiter):
        rate_limiter._memory._hits.pop(f"login_email:{email}", None)
        rate_limiter._memory._hits.pop(f"livekit_user:{user_id}", None)
    if isinstance(session_store, FallbackConcurrentSessionStore):
        to_remove = [
            k for k, (_, uid) in session_store._memory._sessions.items() if uid == user_id
        ]
        for k in to_remove:
            session_store._memory._sessions.pop(k, None)
    budget_prefix = f"{daily_budget_store._prefix}{user_id}:"
    for k in [k for k in daily_budget_store._memory if k.startswith(budget_prefix)]:
        daily_budget_store._memory.pop(k, None)

    # Clear Redis keys if reachable
    try:
        client = create_redis_client()
        patterns = [
            f"s2e:budget:{user_id}:*",
            f"s2e:sessions:user:{user_id}",
            f"s2e:rl:login_email:{email}",
            f"s2e:rl:livekit_user:{user_id}",
        ]
        keys_to_delete: list[str] = []
        for pattern in patterns:
            if "*" in pattern:
                keys_to_delete.extend(list(client.scan_iter(match=pattern)))
            else:
                keys_to_delete.append(pattern)
        if keys_to_delete:
            client.delete(*keys_to_delete)
    except redis.exceptions.RedisError:
        pass


__all__ = [
    "CSRF_HEADER_NAME",
    "ConcurrentSessionStore",
    "DailyBudgetStore",
    "FallbackConcurrentSessionStore",
    "FallbackRateLimiter",
    "InMemoryConcurrentSessionStore",
    "InMemorySlidingWindowRateLimiter",
    "RateLimiterBackend",
    "RedisConcurrentSessionStore",
    "RedisSlidingWindowRateLimiter",
    "clear_user_redis_keys",
    "create_redis_client",
    "daily_budget_store",
    "get_client_ip",
    "logger",
    "rate_limiter",
    "require_csrf_protection",
    "session_store",
]
