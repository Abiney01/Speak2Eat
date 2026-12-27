"""Per-turn latency logging and slow-stage holding line for the voice agent."""

from __future__ import annotations

import asyncio
import inspect
import logging
import random
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from livekit.agents import metrics

from settings import get_agent_settings

if TYPE_CHECKING:
    from livekit.agents import AgentSession

logger = logging.getLogger("speak2eat.latency")

DEFAULT_HOLDING_LINE_THRESHOLD_MS = 1500
DEFAULT_FILLER_STYLE = "plain"
DEFAULT_COOLDOWN_TURNS = 1

TOOL_TO_POOL: dict[str, str] = {
    "search_restaurants": "searching_restaurants",
    "get_menu": "menu_lookup",
    "add_to_cart": "cart_changes",
    "remove_from_cart": "cart_changes",
    "set_cart_item_quantity": "cart_changes",
    "get_cart": "checkout_summary",
    "request_checkout": "checkout_summary",
    "recommend_dishes": "recommendation",
    "get_recommendations": "recommendation",
    "get_usual_order": "menu_lookup",
    "get_past_orders": "menu_lookup",
    "get_pairings": "recommendation",
}

FILLER_POOLS: dict[str, dict[str, tuple[str, ...]]] = {
    "plain": {
        "general": (
            "Hmm, one moment.",
            "Okay, let me think.",
            "Just a second.",
            "Right, give me a moment.",
            "Let me see.",
        ),
        "searching_restaurants": (
            "Let me look for that.",
            "Checking what's available near you.",
            "Okay, looking at restaurants.",
            "Let me see what's open.",
        ),
        "menu_lookup": (
            "Let me check the menu.",
            "Looking at the menu.",
            "Just checking that dish.",
        ),
        "cart_changes": (
            "Adding that now.",
            "Updating your cart.",
            "Let me update that.",
            "Okay, one second, changing your cart.",
        ),
        "checkout_summary": (
            "Let me get your order summary.",
            "Just checking the total.",
            "Pulling up your cart.",
        ),
        "recommendation": (
            "Hmm, let me think of something good.",
            "Let me see what you'd like.",
        ),
    },
    "casual": {
        "general": (
            "Umm, one moment.",
            "Uh, let me think.",
            "Just a second.",
            "Umm, give me a moment.",
            "Let me see.",
        ),
        "searching_restaurants": (
            "Umm, let me look for that.",
            "Checking what's available near you.",
            "Okay, looking at restaurants.",
            "Let me see what's open.",
        ),
        "menu_lookup": (
            "Umm, let me check the menu.",
            "Looking at the menu.",
            "Just checking that dish.",
        ),
        "cart_changes": (
            "Adding that now.",
            "Updating your cart.",
            "Let me update that.",
            "Umm, changing your cart.",
        ),
        "checkout_summary": (
            "Let me get your order summary.",
            "Just checking the total.",
            "Pulling up your cart.",
        ),
        "recommendation": (
            "Umm, let me think of something good.",
            "Let me see what you'd like.",
        ),
    },
}


def _env_threshold_ms() -> int:
    raw = get_agent_settings().holding_line_threshold_ms
    if not raw:
        return DEFAULT_HOLDING_LINE_THRESHOLD_MS
    try:
        value = int(raw)
        return value if value > 0 else DEFAULT_HOLDING_LINE_THRESHOLD_MS
    except ValueError:
        return DEFAULT_HOLDING_LINE_THRESHOLD_MS


def _env_filler_style() -> str:
    raw = get_agent_settings().filler_style
    return raw if raw in FILLER_POOLS else DEFAULT_FILLER_STYLE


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
    """Collects EOU, LLM, and TTS metrics per turn and speaks natural holding lines."""

    def __init__(
        self,
        session: AgentSession,
        threshold_ms: int | None = None,
        style: str | None = None,
        cooldown_turns: int = DEFAULT_COOLDOWN_TURNS,
        rng: random.Random | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._session = session
        self._threshold_ms = threshold_ms if threshold_ms is not None else _env_threshold_ms()
        self._style = style if style in FILLER_POOLS else _env_filler_style()
        self._cooldown_turns = max(0, cooldown_turns)
        self._rng = rng or random.Random()
        self._clock = clock or time.monotonic
        self._turns: dict[str, _TurnTimings] = {}
        self._holding_task: asyncio.Task[None] | None = None
        self._holding_spoken_this_turn = False
        self._has_final_transcript = False
        self._awaiting_transcript_for_new_eos = False
        self._fast_path_turn = False
        self._reply_started = False
        self._eos_monotonic: float | None = None
        self._turns_until_next_filler = 0
        self._last_phrase: str | None = None
        self._active_tools: dict[str, str] = {}
        self._current_pool = "general"
        self._filler_handle: object | None = None
        self._filler_audible = False

    def attach(self) -> None:
        """Subscribe to AgentSession metrics, transcript, tool, and state events."""
        self._session.on("metrics_collected", self._on_metrics_collected)
        self._session.on("user_state_changed", self._on_user_state_changed)
        self._session.on("agent_state_changed", self._on_agent_state_changed)
        self._session.on("user_input_transcribed", self._on_user_input_transcribed)
        self._session.on("tool_execution_updated", self._on_tool_execution_updated)
        self._session.on("speech_created", self._on_speech_created)
        self._session.on("close", self._on_session_close)

    def mark_fast_path(self) -> None:
        """Mark the current turn as a guard/fast-path turn so no filler plays."""
        self._fast_path_turn = True
        self._cancel_holding_timer()

    async def aclose(self) -> None:
        """Cancel and await any pending holding-line timer task."""
        task = self._holding_task
        self._holding_task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    def _on_session_close(self, *_args: object) -> None:
        self._cancel_holding_timer()

    def _cancel_holding_timer(self) -> None:
        if self._holding_task is not None and not self._holding_task.done():
            self._holding_task.cancel()
        self._holding_task = None

    def _reset_turn_state(self) -> None:
        self._cancel_holding_timer()
        self._holding_spoken_this_turn = False
        self._has_final_transcript = False
        self._awaiting_transcript_for_new_eos = False
        self._fast_path_turn = False
        self._reply_started = False
        self._eos_monotonic = None
        self._active_tools.clear()
        self._current_pool = "general"

    def _choose_phrase(self, pool: str) -> str:
        pools = FILLER_POOLS.get(self._style, FILLER_POOLS[DEFAULT_FILLER_STYLE])
        candidates = pools.get(pool) or pools["general"]
        filtered = [p for p in candidates if p != self._last_phrase]
        choices = filtered if filtered else list(candidates)
        return self._rng.choice(choices)

    def _is_session_busy(self) -> bool:
        if self._reply_started:
            return True
        if getattr(self._session, "user_state", None) == "speaking":
            return True
        if getattr(self._session, "agent_state", None) == "speaking":
            return True
        return getattr(self._session, "current_speech", None) is not None

    def _interrupt_active_filler(self) -> None:
        handle = self._filler_handle
        if handle is None:
            return
        done_fn = getattr(handle, "done", None)
        if callable(done_fn) and done_fn():
            return
        interrupt_fn = getattr(handle, "interrupt", None)
        if callable(interrupt_fn):
            try:
                interrupt_fn()
            except RuntimeError:
                pass

    def _start_holding_timer(self, *, delay_seconds: float | None = None) -> None:
        if (
            not self._has_final_transcript
            or self._fast_path_turn
            or self._holding_spoken_this_turn
            or self._reply_started
            or self._turns_until_next_filler > 0
        ):
            return

        self._cancel_holding_timer()
        if self._eos_monotonic is None:
            self._eos_monotonic = self._clock()
        wait_s = (
            max(0.0, delay_seconds)
            if delay_seconds is not None
            else self._threshold_ms / 1000.0
        )

        async def _wait_and_speak() -> None:
            try:
                await asyncio.sleep(wait_s)
                if (
                    self._holding_spoken_this_turn
                    or self._fast_path_turn
                    or not self._has_final_transcript
                    or self._is_session_busy()
                ):
                    return
                pool = self._current_pool
                phrase = self._choose_phrase(pool)
                self._holding_spoken_this_turn = True
                self._last_phrase = phrase
                self._turns_until_next_filler = self._cooldown_turns + 1
                elapsed_ms = (
                    round((self._clock() - self._eos_monotonic) * 1000)
                    if self._eos_monotonic is not None
                    else self._threshold_ms
                )
                logger.info(
                    "HOLDING_LINE pool=%s phrase=%r elapsed_ms=%d",
                    pool,
                    phrase,
                    elapsed_ms,
                )
                result = self._session.say(
                    phrase,
                    allow_interruptions=True,
                    add_to_chat_ctx=False,
                )
                if hasattr(result, "interrupt"):
                    self._filler_handle = result
                    self._filler_audible = False
                    try:
                        if inspect.isawaitable(result):
                            await result
                    finally:
                        self._filler_handle = None
                        self._filler_audible = False
                elif inspect.isawaitable(result):
                    await result
            except asyncio.CancelledError:
                return

        self._holding_task = asyncio.create_task(_wait_and_speak())

    def _on_user_state_changed(self, event: object) -> None:
        old_state = getattr(event, "old_state", None)
        new_state = getattr(event, "new_state", None)
        if new_state == "speaking":
            self._cancel_holding_timer()
            self._interrupt_active_filler()
        elif old_state == "speaking" and new_state == "listening":
            self._awaiting_transcript_for_new_eos = True
            if not self._has_final_transcript:
                self._eos_monotonic = self._clock()

    def _on_user_input_transcribed(self, event: object) -> None:
        raw_text = getattr(event, "transcript", "")
        has_text = isinstance(raw_text, str) and bool(raw_text.strip())
        if not has_text:
            if (
                getattr(event, "is_final", False)
                and self._awaiting_transcript_for_new_eos
                and self._has_final_transcript
                and not self._holding_spoken_this_turn
                and not self._reply_started
                and not self._fast_path_turn
            ):
                self._awaiting_transcript_for_new_eos = False
                elapsed = (
                    self._clock() - self._eos_monotonic
                    if self._eos_monotonic is not None
                    else 0.0
                )
                remaining = max(0.0, (self._threshold_ms / 1000.0) - elapsed)
                self._start_holding_timer(delay_seconds=remaining)
            return

        if not getattr(event, "is_final", False):
            # Real non-empty speech started: cancel any pending filler from the prior turn.
            if self._has_final_transcript:
                self._reset_turn_state()
            return

        if self._reply_started or (self._awaiting_transcript_for_new_eos and self._has_final_transcript):
            self._reset_turn_state()
        elif self._holding_spoken_this_turn:
            return
        self._awaiting_transcript_for_new_eos = False

        if self._turns_until_next_filler > 0:
            self._turns_until_next_filler -= 1
        self._has_final_transcript = True
        if self._eos_monotonic is None:
            self._eos_monotonic = self._clock()
        if getattr(event, "fast_path", False):
            self.mark_fast_path()
            return
        self._start_holding_timer()

    def _on_speech_created(self, event: object) -> None:
        if getattr(event, "source", None) != "generate_reply":
            return
        self._reply_started = True
        self._cancel_holding_timer()
        handle = self._filler_handle
        if handle is not None and not self._filler_audible:
            done_fn = getattr(handle, "done", None)
            if not (callable(done_fn) and done_fn()):
                try:
                    handle.interrupt()
                except RuntimeError:
                    pass

    def _on_tool_execution_updated(self, event: object) -> None:
        update = getattr(event, "update", None)
        if update is None:
            return
        update_type = getattr(update, "type", None)
        if update_type == "tool_call_started":
            fn = getattr(update, "function_call", None)
            tool_name = getattr(fn, "name", None) or ""
            call_id = getattr(fn, "call_id", None) or tool_name
            pool = TOOL_TO_POOL.get(tool_name, "general")
            self._active_tools[call_id] = pool
            self._current_pool = pool
            if self._has_final_transcript and self._holding_task is None:
                self._start_holding_timer()
        elif update_type == "tool_call_ended":
            call_id = getattr(update, "call_id", None)
            if call_id is not None:
                self._active_tools.pop(call_id, None)
            if self._active_tools:
                self._current_pool = next(reversed(self._active_tools.values()))
            else:
                self._current_pool = "general"

    def _on_agent_state_changed(self, event: object) -> None:
        new_state = getattr(event, "new_state", None)
        if new_state == "speaking":
            if self._filler_handle is not None:
                self._filler_audible = True
            else:
                self._reply_started = True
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
            if self._filler_handle is not None:
                self._filler_audible = True
            else:
                self._reply_started = True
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
