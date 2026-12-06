"""Sliding-window rate limiters and shared Redis/env helpers."""

import logging
import secrets
import time
from collections import defaultdict, deque
from typing import Any, Protocol

import redis
from fastapi import HTTPException, status

from app.settings import settings

logger = logging.getLogger("speak2eat.security")

_REDIS_FALLBACK_WARNED = False


def _is_dev_env() -> bool:
    return settings.app_env.strip().lower() == "dev"


def _warn_redis_fallback(component: str, exc: Exception) -> None:
    global _REDIS_FALLBACK_WARNED
    if not _REDIS_FALLBACK_WARNED:
        logger.warning(
            "Redis unavailable for %s in dev (%s); falling back to in-memory store.",
            component,
            type(exc).__name__,
        )
        _REDIS_FALLBACK_WARNED = True


def create_redis_client() -> redis.Redis:
    """Create a Redis client from settings.redis_url with short socket timeouts."""
    return redis.Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=0.25,
        socket_timeout=0.5,
    )


class RateLimiterBackend(Protocol):
    """Interface for sliding-window rate limiters."""

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        """Raise 429 if key exceeds limit within window_seconds."""
        ...

    def reset(self) -> None:
        """Clear all recorded rate-limit buckets."""
        ...


class InMemorySlidingWindowRateLimiter:
    """In-memory per-key sliding window rate limiter."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        """Raise 429 with Retry-After if key exceeds limit within window_seconds."""
        now = time.monotonic()
        bucket = self._hits[key]
        cutoff = now - window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded",
                headers={"Retry-After": str(retry_after)},
            )
        bucket.append(now)

    def reset(self) -> None:
        """Clear all recorded rate-limit buckets."""
        self._hits.clear()


class RedisSlidingWindowRateLimiter:
    """Redis ZSET-backed sliding-window rate limiter."""

    def __init__(self, client: Any, prefix: str = "s2e:rl:") -> None:
        self._client = client
        self._prefix = prefix

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        """Raise 429 with Retry-After if key exceeds limit within window_seconds."""
        now = time.time()
        redis_key = f"{self._prefix}{key}"
        cutoff = now - window_seconds

        pipe = self._client.pipeline()
        pipe.zremrangebyscore(redis_key, 0, cutoff)
        pipe.zcard(redis_key)
        pipe.zrange(redis_key, 0, 0, withscores=True)
        _, count, oldest = pipe.execute()

        if int(count) >= limit:
            oldest_ts = float(oldest[0][1]) if oldest else now
            retry_after = max(1, int(window_seconds - (now - oldest_ts)) + 1)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded",
                headers={"Retry-After": str(retry_after)},
            )

        member = f"{now}:{secrets.token_hex(4)}"
        pipe2 = self._client.pipeline()
        pipe2.zadd(redis_key, {member: now})
        pipe2.expire(redis_key, max(1, window_seconds + 1))
        pipe2.execute()

    def reset(self) -> None:
        """Clear all recorded rate-limit buckets under prefix."""
        keys = list(self._client.scan_iter(match=f"{self._prefix}*"))
        if keys:
            self._client.delete(*keys)


class FallbackRateLimiter:
    """Uses Redis in production and falls back to in-memory only when APP_ENV=dev."""

    def __init__(self, redis_client: Any | None = None) -> None:
        self._memory = InMemorySlidingWindowRateLimiter()
        self._redis_client = redis_client
        self._redis = (
            RedisSlidingWindowRateLimiter(redis_client)
            if redis_client is not None
            else None
        )
        self._dev_skip_until: float = 0.0

    def _get_redis(self) -> RedisSlidingWindowRateLimiter:
        if self._redis is None:
            self._redis_client = create_redis_client()
            self._redis = RedisSlidingWindowRateLimiter(self._redis_client)
        return self._redis

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        """Check rate limit using Redis, or in-memory fallback in dev only."""
        if _is_dev_env() and time.monotonic() < self._dev_skip_until:
            self._memory.check(key, limit, window_seconds)
            return
        try:
            self._get_redis().check(key, limit, window_seconds)
        except redis.exceptions.RedisError as exc:
            if _is_dev_env():
                _warn_redis_fallback("rate_limiter", exc)
                self._dev_skip_until = time.monotonic() + 30.0
                self._memory.check(key, limit, window_seconds)
                return
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiting service unavailable.",
            ) from exc

    def reset(self) -> None:
        """Reset in-memory state (and Redis state if reachable)."""
        self._memory.reset()
        if _is_dev_env() and time.monotonic() < self._dev_skip_until:
            return
        if self._redis is not None:
            try:
                self._redis.reset()
            except redis.exceptions.RedisError:
                pass


rate_limiter: RateLimiterBackend = FallbackRateLimiter()
