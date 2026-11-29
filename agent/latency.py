"""Per-turn latency logging and slow-stage holding line for the voice agent."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from livekit.agents import metrics

if TYPE_CHECKING:
    from livekit.agents import AgentSession

logger = logging.getLogger("speak2eat.latency")

HOLDING_LINE_THRESHOLD_MS = 2500
HOLDING_LINE_TEXT = "One moment."

_REDACTION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"), r"\1[REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"\bgAAAA[A-Za-z0-9_-]{16,}={0,2}\b"), "[REDACTED_TOKEN]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_KEY]"),
    (re.compile(r"(?i)(speak2eat_session\s*=\s*)[^;\s]+"), r"\1[REDACTED]"),
    (
        re.compile(
            r"(?i)\b(password|passwd|secret|token|cookie|api_key|authorization)\b\s*([=:])\s*(['\"]?)[^\s,;'\"]+\3"
        ),
        r"\1\2\3[REDACTED]\3",
    ),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?<!\w)(?:\+?\d[\d\s\-().]{8,}\d)(?!\w)"), "[REDACTED_PHONE]"),
    (re.compile(r"\b\d{6,}\b"), "[REDACTED_DIGITS]"),
    (
        re.compile(
            r"(?i)\b(?:flat|apt|apartment|house|floor|plot|street|st\.|road|rd\.|lane|pin|pincode)\s*(?:no\.?|#|:)?\s*[A-Za-z0-9\-/]{1,12}\b"
        ),
        "[REDACTED_ADDR]",
    ),
]


def redact_text(text: str) -> str:
    """Mask PII and secrets from a log string."""
    result = text
    for pattern, replacement in _REDACTION_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


class RedactingFilter(logging.Filter):
    """Logging filter that redacts PII, tokens, cookies, and passwords from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Redact formatted message in-place before emission."""
        message = record.getMessage()
        redacted = redact_text(message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


def configure_logging() -> None:
    """Attach RedactingFilter and keep httpx and noisy client libraries at WARNING."""
    for name in ("httpx", "httpcore", "openai", "urllib3"):
        logging.getLogger(name).setLevel(logging.WARNING)

    root = logging.getLogger()
    if not any(isinstance(f, RedactingFilter) for f in root.filters):
        root.addFilter(RedactingFilter())
    for handler in root.handlers:
        if not any(isinstance(f, RedactingFilter) for f in handler.filters):
            handler.addFilter(RedactingFilter())


@dataclass
class _TurnTimings:
    eou_to_stt_ms: int | None = None
    stt_to_llm_ms: int | None = None
    llm_to_audio_ms: int | None = None
    logged: bool = False


class TurnLatencyTracker:
    """Collects EOU, LLM, and TTS metrics per turn and logs one line per turn."""

    def __init__(
        self,
        session: AgentSession,
        threshold_ms: int = HOLDING_LINE_THRESHOLD_MS,
    ) -> None:
        self._session = session
        self._threshold_ms = threshold_ms
        self._turns: dict[str, _TurnTimings] = {}
        self._holding_task: asyncio.Task[None] | None = None
        self._holding_spoken = False

    def attach(self) -> None:
        """Subscribe to AgentSession metrics and state events."""
        self._session.on("metrics_collected", self._on_metrics_collected)
        self._session.on("user_state_changed", self._on_user_state_changed)
        self._session.on("agent_state_changed", self._on_agent_state_changed)

    def _cancel_holding_timer(self) -> None:
        if self._holding_task is not None and not self._holding_task.done():
            self._holding_task.cancel()
        self._holding_task = None

    def _start_holding_timer(self) -> None:
        self._cancel_holding_timer()
        self._holding_spoken = False

        async def _wait_and_speak() -> None:
            try:
                await asyncio.sleep(self._threshold_ms / 1000.0)
                if not self._holding_spoken:
                    self._holding_spoken = True
                    await self._session.say(
                        HOLDING_LINE_TEXT,
                        allow_interruptions=True,
                    )
            except asyncio.CancelledError:
                return

        self._holding_task = asyncio.create_task(_wait_and_speak())

    def _on_user_state_changed(self, event: object) -> None:
        old_state = getattr(event, "old_state", None)
        new_state = getattr(event, "new_state", None)
        if new_state == "speaking":
            self._cancel_holding_timer()
        elif old_state == "speaking" and new_state == "listening":
            self._start_holding_timer()

    def _on_agent_state_changed(self, event: object) -> None:
        new_state = getattr(event, "new_state", None)
        if new_state == "speaking":
            self._holding_spoken = True
            self._cancel_holding_timer()

    def _on_metrics_collected(self, event: object) -> None:
        metric = getattr(event, "metrics", event)
        self.record_metric(metric)

    def record_metric(self, metric: object) -> None:
        """Record an EOU, LLM, or TTS metric and log once all three are present."""
        speech_id = getattr(metric, "speech_id", None)
        if not speech_id:
            return

        turn = self._turns.setdefault(speech_id, _TurnTimings())

        if isinstance(metric, metrics.EOUMetrics):
            turn.eou_to_stt_ms = round(metric.transcription_delay * 1000)
        elif isinstance(metric, metrics.LLMMetrics) and not metric.cancelled:
            turn.stt_to_llm_ms = round(metric.ttft * 1000)
        elif isinstance(metric, metrics.TTSMetrics) and not metric.cancelled:
            self._holding_spoken = True
            self._cancel_holding_timer()
            if turn.llm_to_audio_ms is None:
                turn.llm_to_audio_ms = round(metric.ttfb * 1000)

        if (
            not turn.logged
            and turn.eou_to_stt_ms is not None
            and turn.stt_to_llm_ms is not None
            and turn.llm_to_audio_ms is not None
        ):
            turn.logged = True
            total_ms = (
                turn.eou_to_stt_ms + turn.stt_to_llm_ms + turn.llm_to_audio_ms
            )
            logger.info(
                "TURN_LATENCY speech_id=%s eou_to_stt_ms=%d stt_to_llm_ms=%d "
                "llm_to_audio_ms=%d total_ms=%d",
                speech_id,
                turn.eou_to_stt_ms,
                turn.stt_to_llm_ms,
                turn.llm_to_audio_ms,
                total_ms,
            )
            self._turns.pop(speech_id, None)
