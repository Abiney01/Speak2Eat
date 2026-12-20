"""Session duration, idle timeout, turn-rate, and token budget enforcement for the voice agent."""

from __future__ import annotations

import asyncio
import logging
import ssl
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TypeVar

import httpx
from pydantic import SecretStr

from settings import get_agent_settings

logger = logging.getLogger("speak2eat.limits")
_DEFAULT_SSL_CONTEXT = ssl.create_default_context()
_SHARED_HTTP_CLIENT: httpx.AsyncClient | None = None
_SHARED_HTTP_LOOP: asyncio.AbstractEventLoop | None = None


def get_shared_http_client() -> httpx.AsyncClient:
    """Return a shared httpx.AsyncClient bound to the current running event loop."""
    global _SHARED_HTTP_CLIENT, _SHARED_HTTP_LOOP
    try:
        current_loop = asyncio.get_running_loop()
    except RuntimeError:
        current_loop = None
    if (
        _SHARED_HTTP_CLIENT is None
        or _SHARED_HTTP_CLIENT.is_closed
        or (current_loop is not None and _SHARED_HTTP_LOOP is not current_loop)
    ):
        _SHARED_HTTP_CLIENT = httpx.AsyncClient(timeout=5.0, verify=_DEFAULT_SSL_CONTEXT)
        _SHARED_HTTP_LOOP = current_loop
    return _SHARED_HTTP_CLIENT

T = TypeVar("T")

CLOSING_LINE_MAX_DURATION = (
    "We have reached the maximum session time. Please start a new session when you are ready."
)
CLOSING_LINE_IDLE = (
    "I have not heard anything for a while, so I am ending this session. Talk soon!"
)
CLOSING_LINE_TURN_RATE = (
    "You are sending too many requests right now. Let us pause and start a fresh session."
)
CLOSING_LINE_SESSION_BUDGET = (
    "We have reached the limit for this session. Please start a new session to continue."
)
CLOSING_LINE_DAILY_BUDGET = (
    "You have reached your daily usage limit. Please try again tomorrow."
)


@dataclass(frozen=True)
class AgentLimitsConfig:
    """Limits and budgets loaded from cached AgentSettings."""

    max_session_duration_seconds: int = 1800
    session_idle_timeout_seconds: int = 300
    max_turns_per_minute: int = 30
    max_chat_turns_per_minute: int = 60
    max_history_turns: int = 12
    llm_max_output_tokens: int = 300
    max_session_tokens: int = 16000
    max_user_daily_tokens: int = 100000
    backend_url: str = "http://localhost:8000"
    agent_secret: SecretStr = field(default_factory=lambda: SecretStr(""), repr=False)

    @classmethod
    def from_env(cls) -> AgentLimitsConfig:
        """Load limit settings from cached AgentSettings."""
        cfg = get_agent_settings()
        return cls(
            max_session_duration_seconds=cfg.max_session_duration_seconds,
            session_idle_timeout_seconds=cfg.session_idle_timeout_seconds,
            max_turns_per_minute=cfg.max_turns_per_minute,
            max_chat_turns_per_minute=cfg.max_chat_turns_per_minute,
            max_history_turns=cfg.max_history_turns,
            llm_max_output_tokens=cfg.llm_max_output_tokens,
            max_session_tokens=cfg.max_session_tokens,
            max_user_daily_tokens=cfg.max_user_daily_tokens,
            backend_url=cfg.backend_internal_url,
            agent_secret=cfg.agent_internal_secret,
        )


def is_daily_limit_429(exc: Exception) -> bool:
    """Return True if an exception indicates a daily/quota 429 that must not be retried."""
    text = str(exc).lower()
    return (
        "429" in text
        and any(
            marker in text
            for marker in ("insufficient_quota", "daily", "requests per day", "tokens per day")
        )
    )


class SessionLimitsController:
    """Tracks session duration, idle time, turn rate, and token budgets."""

    def __init__(
        self,
        config: AgentLimitsConfig,
        *,
        user_id: str = "",
        session_id: str = "",
        room: str = "",
        now_fn: Callable[[], float] = time.monotonic,
        http_client: httpx.AsyncClient | None = None,
        ssl_context: ssl.SSLContext | None = None,
    ) -> None:
        self.config = config
        self.user_id = user_id
        self.session_id = session_id
        self.room = room
        self._now = now_fn
        self._http_client = http_client
        self._owns_http_client = http_client is None
        self._ssl_context = ssl_context or _DEFAULT_SSL_CONTEXT
        now = self._now()
        self.started_at = now
        self.last_activity_at = now
        self.turn_timestamps: deque[float] = deque()
        self.chat_turn_timestamps: deque[float] = deque()
        self.session_tokens = 0
        self.ended = False

    def _get_http_client(self) -> httpx.AsyncClient:
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(timeout=2.0, verify=self._ssl_context)
        return self._http_client

    async def aclose(self) -> None:
        """Close the shared httpx.AsyncClient if owned by this controller."""
        if self._owns_http_client and self._http_client is not None:
            client = self._http_client
            self._http_client = None
            if hasattr(client, "aclose"):
                await client.aclose()

    def touch_activity(self) -> None:
        """Reset idle timer on user/agent activity."""
        self.last_activity_at = self._now()

    def record_turn(self) -> str | None:
        """Record a user turn and return a closing line if turns-per-minute is exceeded."""
        now = self._now()
        self.last_activity_at = now
        cutoff = now - 60.0
        while self.turn_timestamps and self.turn_timestamps[0] <= cutoff:
            self.turn_timestamps.popleft()
        if len(self.turn_timestamps) >= self.config.max_turns_per_minute:
            logger.info(
                "BUDGET_EVENT reason=turns_per_minute user_id=%s session_id=%s count=%d",
                self.user_id,
                self.session_id,
                len(self.turn_timestamps),
            )
            return CLOSING_LINE_TURN_RATE
        self.turn_timestamps.append(now)
        return None

    def record_chat_turn(self) -> bool:
        """Record a chat turn and return False if chat turns-per-minute is exceeded."""
        now = self._now()
        self.last_activity_at = now
        cutoff = now - 60.0
        while self.chat_turn_timestamps and self.chat_turn_timestamps[0] <= cutoff:
            self.chat_turn_timestamps.popleft()
        if len(self.chat_turn_timestamps) >= self.config.max_chat_turns_per_minute:
            logger.info(
                "BUDGET_EVENT reason=chat_turns_per_minute user_id=%s session_id=%s count=%d",
                self.user_id,
                self.session_id,
                len(self.chat_turn_timestamps),
            )
            return False
        self.chat_turn_timestamps.append(now)
        return True

    def record_llm_tokens(self, tokens: int) -> str | None:
        """Accumulate session tokens and return a closing line if per-session budget is exceeded."""
        if tokens <= 0:
            return None
        self.session_tokens += tokens
        if self.session_tokens >= self.config.max_session_tokens:
            logger.info(
                "BUDGET_EVENT reason=session_tokens user_id=%s session_id=%s used=%d limit=%d",
                self.user_id,
                self.session_id,
                self.session_tokens,
                self.config.max_session_tokens,
            )
            return CLOSING_LINE_SESSION_BUDGET
        return None

    def check_timeouts(self) -> str | None:
        """Return a closing line if max session length or idle timeout has elapsed."""
        now = self._now()
        if (now - self.started_at) >= self.config.max_session_duration_seconds:
            logger.info(
                "BUDGET_EVENT reason=max_session_duration user_id=%s session_id=%s",
                self.user_id,
                self.session_id,
            )
            return CLOSING_LINE_MAX_DURATION
        if (now - self.last_activity_at) >= self.config.session_idle_timeout_seconds:
            logger.info(
                "BUDGET_EVENT reason=idle_timeout user_id=%s session_id=%s",
                self.user_id,
                self.session_id,
            )
            return CLOSING_LINE_IDLE
        return None

    def trim_history(self, messages: list[T]) -> list[T]:
        """Bound conversation history to max_history_turns user+assistant pairs."""
        max_messages = max(2, self.config.max_history_turns * 2)
        if len(messages) <= max_messages:
            return messages
        return messages[-max_messages:]

    async def report_daily_tokens(self, tokens: int) -> str | None:
        """Report tokens to backend Redis daily budget and return closing line if exhausted."""
        if not self.user_id or tokens <= 0:
            return None
        try:
            client = self._get_http_client()
            resp = await client.post(
                f"{self.config.backend_url}/api/livekit/internal/budget",
                json={"user_id": self.user_id, "tokens": tokens},
                headers={"X-Agent-Secret": self.config.agent_secret.get_secret_value()},
            )
            if resp.status_code == 200:
                data = resp.json()
                if data.get("exhausted"):
                    logger.info(
                        "BUDGET_EVENT reason=user_daily_tokens user_id=%s session_id=%s",
                        self.user_id,
                        self.session_id,
                    )
                    return CLOSING_LINE_DAILY_BUDGET
        except httpx.HTTPError:
            pass
        return None

    async def release_slot(self) -> None:
        """Notify backend to release the concurrent session slot."""
        if not self.room:
            return
        try:
            client = self._get_http_client()
            await client.post(
                f"{self.config.backend_url}/api/livekit/internal/release",
                json={"room": self.room, "user_id": self.user_id or None},
                headers={"X-Agent-Secret": self.config.agent_secret.get_secret_value()},
            )
        except httpx.HTTPError:
            pass


async def monitor_session_timeouts(
    controller: SessionLimitsController,
    on_limit_hit: Callable[[str], Awaitable[None]],
    poll_interval_seconds: float = 1.0,
) -> None:
    """Periodically check max duration and idle timeouts until the session ends."""
    while not controller.ended:
        await asyncio.sleep(poll_interval_seconds)
        if controller.ended:
            return
        closing_line = controller.check_timeouts()
        if closing_line is not None:
            await on_limit_hit(closing_line)
            return
