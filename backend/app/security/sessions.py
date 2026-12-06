"""Global and per-user concurrent session tracking."""

import time
from typing import Any, Protocol

import redis
from fastapi import HTTPException, status

from app.security.rate_limit import (
    _is_dev_env,
    _warn_redis_fallback,
    create_redis_client,
)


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
    """Uses Redis in production and falls back to in-memory only when APP_ENV=development."""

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
