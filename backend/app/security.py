"""Shared security helpers: client IP extraction and rate/session limiters."""

import time
from collections import defaultdict, deque
from typing import Protocol

from fastapi import HTTPException, Request, status

from app.settings import settings


class RateLimiterBackend(Protocol):
    """Interface for sliding-window rate limiters (in-memory now; swap for Redis in multi-worker deployments)."""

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


rate_limiter: RateLimiterBackend = InMemorySlidingWindowRateLimiter()


class ConcurrentSessionStore(Protocol):
    """Interface for global concurrent session tracking (in-memory now; swap for Redis in multi-worker deployments)."""

    def acquire(self, key: str, ttl_seconds: int, max_concurrent: int) -> bool:
        """Reserve a concurrent session slot if below max_concurrent."""
        ...

    def release(self, key: str) -> None:
        """Release a concurrent session slot."""
        ...

    def active_count(self) -> int:
        """Return the number of currently active non-expired sessions."""
        ...

    def reset(self) -> None:
        """Clear all tracked sessions."""
        ...


class InMemoryConcurrentSessionStore:
    """In-memory global concurrent session tracker with TTL expiry."""

    def __init__(self) -> None:
        self._sessions: dict[str, float] = {}

    def _prune(self, now: float) -> None:
        expired = [k for k, exp in self._sessions.items() if exp <= now]
        for k in expired:
            del self._sessions[k]

    def acquire(self, key: str, ttl_seconds: int, max_concurrent: int) -> bool:
        """Reserve a slot for key if active sessions < max_concurrent."""
        now = time.monotonic()
        self._prune(now)
        if key not in self._sessions and len(self._sessions) >= max_concurrent:
            return False
        self._sessions[key] = now + ttl_seconds
        return True

    def release(self, key: str) -> None:
        """Release a slot if present."""
        self._sessions.pop(key, None)

    def active_count(self) -> int:
        """Return count of active non-expired sessions."""
        self._prune(time.monotonic())
        return len(self._sessions)

    def reset(self) -> None:
        """Clear all tracked sessions."""
        self._sessions.clear()


session_store: ConcurrentSessionStore = InMemoryConcurrentSessionStore()


def get_client_ip(request: Request) -> str:
    """Extract client IP from direct peer, or X-Forwarded-For only if TRUSTED_PROXY is True."""
    if settings.trusted_proxy:
        xff = request.headers.get("x-forwarded-for", "").strip()
        if xff:
            first_ip = xff.split(",")[0].strip()
            if first_ip:
                return first_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"
