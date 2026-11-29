"""Shared security helpers: client IP, CSRF, Redis-backed limiters, session & budget stores."""

import logging
import secrets
import time
from collections import defaultdict, deque
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.parse import urlparse

import redis
from fastapi import HTTPException, Request, status

from app.settings import settings

logger = logging.getLogger("speak2eat.security")

CSRF_HEADER_NAME = "X-Requested-With"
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


class ConcurrentSessionStore(Protocol):
    """Interface for global and per-user concurrent session tracking."""

    def acquire(
        self,
        key: str,
        ttl_seconds: int,
        max_concurrent: int,
        user_id: str | None = None,
        max_per_user: int | None = None,
    ) -> bool:
        """Reserve a concurrent session slot if below global and per-user caps."""
        ...

    def release(self, key: str, user_id: str | None = None) -> None:
        """Release a concurrent session slot."""
        ...

    def active_count(self) -> int:
        """Return the number of currently active non-expired sessions."""
        ...

    def reset(self) -> None:
        """Clear all tracked sessions."""
        ...


class InMemoryConcurrentSessionStore:
    """In-memory global and per-user concurrent session tracker with TTL expiry."""

    def __init__(self) -> None:
        self._sessions: dict[str, tuple[float, str | None]] = {}

    def _prune(self, now: float) -> None:
        expired = [k for k, (exp, _) in self._sessions.items() if exp <= now]
        for k in expired:
            del self._sessions[k]

    def acquire(
        self,
        key: str,
        ttl_seconds: int,
        max_concurrent: int,
        user_id: str | None = None,
        max_per_user: int | None = None,
    ) -> bool:
        """Reserve a slot for key if global and per-user limits allow."""
        now = time.monotonic()
        self._prune(now)
        if key not in self._sessions and len(self._sessions) >= max_concurrent:
            return False
        if user_id is not None and max_per_user is not None:
            user_count = sum(
                1 for k, (_, uid) in self._sessions.items() if uid == user_id and k != key
            )
            if user_count >= max_per_user:
                return False
        self._sessions[key] = (now + ttl_seconds, user_id)
        return True

    def release(self, key: str, user_id: str | None = None) -> None:
        """Release a slot if present (if user_id is given, only if owned by user_id)."""
        existing = self._sessions.get(key)
        if existing is None:
            return
        if user_id is not None and existing[1] is not None and existing[1] != user_id:
            return
        self._sessions.pop(key, None)

    def active_count(self) -> int:
        """Return count of active non-expired sessions."""
        self._prune(time.monotonic())
        return len(self._sessions)

    def reset(self) -> None:
        """Clear all tracked sessions."""
        self._sessions.clear()


class RedisConcurrentSessionStore:
    """Redis-backed global and per-user concurrent session store with TTL expiry."""

    def __init__(self, client: Any, prefix: str = "s2e:sessions:") -> None:
        self._client = client
        self._prefix = prefix
        self._active_key = f"{prefix}active"
        self._owners_key = f"{prefix}owners"

    def _user_key(self, user_id: str) -> str:
        return f"{self._prefix}user:{user_id}"

    def acquire(
        self,
        key: str,
        ttl_seconds: int,
        max_concurrent: int,
        user_id: str | None = None,
        max_per_user: int | None = None,
    ) -> bool:
        """Reserve a slot if global and per-user active counts are below caps."""
        now = time.time()
        exp = now + ttl_seconds

        pipe = self._client.pipeline()
        pipe.zremrangebyscore(self._active_key, 0, now)
        pipe.zscore(self._active_key, key)
        pipe.zcard(self._active_key)
        if user_id is not None:
            ukey = self._user_key(user_id)
            pipe.zremrangebyscore(ukey, 0, now)
            pipe.zscore(ukey, key)
            pipe.zcard(ukey)
        results = pipe.execute()

        existing_global = results[1]
        global_count = int(results[2])
        if existing_global is None and global_count >= max_concurrent:
            return False

        if user_id is not None and max_per_user is not None:
            existing_user = results[4]
            user_count = int(results[5])
            if existing_user is None and user_count >= max_per_user:
                return False

        pipe2 = self._client.pipeline()
        pipe2.zadd(self._active_key, {key: exp})
        pipe2.expire(self._active_key, max(1, ttl_seconds + 60))
        if user_id is not None:
            ukey = self._user_key(user_id)
            pipe2.zadd(ukey, {key: exp})
            pipe2.expire(ukey, max(1, ttl_seconds + 60))
            pipe2.hset(self._owners_key, key, user_id)
        pipe2.execute()
        return True

    def release(self, key: str, user_id: str | None = None) -> None:
        """Release a session slot from global and per-user tracking."""
        owner = self._client.hget(self._owners_key, key)
        if user_id is not None and owner is not None and owner != user_id:
            return
        pipe = self._client.pipeline()
        pipe.zrem(self._active_key, key)
        pipe.hdel(self._owners_key, key)
        if owner:
            pipe.zrem(self._user_key(str(owner)), key)
        pipe.execute()

    def active_count(self) -> int:
        """Return count of active non-expired global sessions."""
        now = time.time()
        pipe = self._client.pipeline()
        pipe.zremrangebyscore(self._active_key, 0, now)
        pipe.zcard(self._active_key)
        _, count = pipe.execute()
        return int(count)

    def reset(self) -> None:
        """Clear all tracked session keys."""
        keys = list(self._client.scan_iter(match=f"{self._prefix}*"))
        if keys:
            self._client.delete(*keys)


class FallbackConcurrentSessionStore:
    """Uses Redis in production and falls back to in-memory only when APP_ENV=dev."""

    def __init__(self, redis_client: Any | None = None) -> None:
        self._memory = InMemoryConcurrentSessionStore()
        self._redis_client = redis_client
        self._redis = (
            RedisConcurrentSessionStore(redis_client)
            if redis_client is not None
            else None
        )
        self._dev_skip_until: float = 0.0

    def _get_redis(self) -> RedisConcurrentSessionStore:
        if self._redis is None:
            self._redis_client = create_redis_client()
            self._redis = RedisConcurrentSessionStore(self._redis_client)
        return self._redis

    def acquire(
        self,
        key: str,
        ttl_seconds: int,
        max_concurrent: int,
        user_id: str | None = None,
        max_per_user: int | None = None,
    ) -> bool:
        """Reserve a concurrent session slot via Redis, or in-memory in dev only."""
        if _is_dev_env() and time.monotonic() < self._dev_skip_until:
            return self._memory.acquire(
                key,
                ttl_seconds,
                max_concurrent,
                user_id=user_id,
                max_per_user=max_per_user,
            )
        try:
            return self._get_redis().acquire(
                key,
                ttl_seconds,
                max_concurrent,
                user_id=user_id,
                max_per_user=max_per_user,
            )
        except redis.exceptions.RedisError as exc:
            if _is_dev_env():
                _warn_redis_fallback("session_store", exc)
                self._dev_skip_until = time.monotonic() + 30.0
                return self._memory.acquire(
                    key,
                    ttl_seconds,
                    max_concurrent,
                    user_id=user_id,
                    max_per_user=max_per_user,
                )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Session tracking service unavailable.",
            ) from exc

    def release(self, key: str, user_id: str | None = None) -> None:
        """Release a concurrent session slot."""
        if _is_dev_env() and time.monotonic() < self._dev_skip_until:
            self._memory.release(key, user_id=user_id)
            return
        try:
            self._get_redis().release(key, user_id=user_id)
        except redis.exceptions.RedisError as exc:
            if _is_dev_env():
                _warn_redis_fallback("session_store", exc)
                self._dev_skip_until = time.monotonic() + 30.0
                self._memory.release(key, user_id=user_id)

    def active_count(self) -> int:
        """Return active session count."""
        if _is_dev_env() and time.monotonic() < self._dev_skip_until:
            return self._memory.active_count()
        try:
            return self._get_redis().active_count()
        except redis.exceptions.RedisError as exc:
            if _is_dev_env():
                _warn_redis_fallback("session_store", exc)
                self._dev_skip_until = time.monotonic() + 30.0
                return self._memory.active_count()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Session tracking service unavailable.",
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


session_store: ConcurrentSessionStore = FallbackConcurrentSessionStore()


class DailyBudgetStore:
    """Tracks per-user daily token usage in Redis with in-memory dev fallback."""

    def __init__(self, redis_client: Any | None = None, prefix: str = "s2e:budget:") -> None:
        self._redis_client = redis_client
        self._prefix = prefix
        self._memory: dict[str, int] = defaultdict(int)
        self._dev_skip_until: float = 0.0

    def _today_key(self, user_id: str) -> str:
        day = datetime.now(UTC).strftime("%Y-%m-%d")
        return f"{self._prefix}{user_id}:{day}"

    def _get_client(self) -> Any:
        if self._redis_client is None:
            self._redis_client = create_redis_client()
        return self._redis_client

    def get_usage(self, user_id: str) -> int:
        """Return tokens used today by user_id."""
        key = self._today_key(user_id)
        if _is_dev_env() and time.monotonic() < self._dev_skip_until:
            return self._memory[key]
        try:
            val = self._get_client().get(key)
            return int(val) if val is not None else 0
        except redis.exceptions.RedisError as exc:
            if _is_dev_env():
                _warn_redis_fallback("daily_budget", exc)
                self._dev_skip_until = time.monotonic() + 30.0
                return self._memory[key]
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Budget service unavailable.",
            ) from exc

    def add_tokens(self, user_id: str, tokens: int) -> int:
        """Increment today's token usage for user_id and return the new total."""
        if tokens <= 0:
            return self.get_usage(user_id)
        key = self._today_key(user_id)
        if _is_dev_env() and time.monotonic() < self._dev_skip_until:
            self._memory[key] += tokens
            return self._memory[key]
        try:
            client = self._get_client()
            pipe = client.pipeline()
            pipe.incrby(key, tokens)
            pipe.expire(key, 86400)
            total, _ = pipe.execute()
            return int(total)
        except redis.exceptions.RedisError as exc:
            if _is_dev_env():
                _warn_redis_fallback("daily_budget", exc)
                self._dev_skip_until = time.monotonic() + 30.0
                self._memory[key] += tokens
                return self._memory[key]
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Budget service unavailable.",
            ) from exc

    def reset(self) -> None:
        """Clear in-memory and Redis budget keys."""
        self._memory.clear()
        if _is_dev_env() and time.monotonic() < self._dev_skip_until:
            return
        if self._redis_client is not None:
            try:
                keys = list(self._redis_client.scan_iter(match=f"{self._prefix}*"))
                if keys:
                    self._redis_client.delete(*keys)
            except redis.exceptions.RedisError:
                pass


daily_budget_store = DailyBudgetStore()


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


def _extract_origin(url_value: str) -> str:
    """Return scheme://netloc for a URL or Origin header value."""
    parsed = urlparse(url_value.strip())
    if not parsed.scheme or not parsed.netloc:
        return ""
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def require_csrf_protection(request: Request) -> None:
    """Enforce JSON content-type, custom header, and Origin/Referer allowlist on state-changing requests."""
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return

    content_type = request.headers.get("content-type", "")
    media_type = content_type.split(";", 1)[0].strip().lower()
    if media_type != "application/json":
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Content-Type must be application/json",
        )

    if not request.headers.get(CSRF_HEADER_NAME, "").strip():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing required CSRF header",
        )

    allowed_origins = {origin.lower() for origin in settings.cors_origins}
    origin = request.headers.get("origin", "").strip()
    if origin:
        if _extract_origin(origin) not in allowed_origins:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Origin not allowed",
            )
        return

    referer = request.headers.get("referer", "").strip()
    if referer and _extract_origin(referer) not in allowed_origins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Referer not allowed",
        )
