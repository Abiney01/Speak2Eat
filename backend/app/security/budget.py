"""Per-user daily token budget tracking."""

import time
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

import redis
from fastapi import HTTPException, status

from app.security.rate_limit import (
    _is_dev_env,
    _warn_redis_fallback,
    create_redis_client,
)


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
