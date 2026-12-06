"""Unit tests for per-turn latency logging and natural holding lines."""

import asyncio
import logging
import random
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from livekit.agents import metrics

from latency import (
    FILLER_POOLS,
    TOOL_TO_POOL,
    TurnLatencyTracker,
    configure_logging,
)


@pytest.fixture(autouse=True)
def _clear_filler_style_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FILLER_STYLE", raising=False)


class _FakeSession:
    """Minimal fake AgentSession supporting .on(), .emit(), and async .say()."""

    def __init__(self) -> None:
        self._handlers: dict[str, list] = {}
        self.agent_state: str = "listening"
        self.current_speech: object | None = None
        self.say = AsyncMock()

    def on(self, event: str, handler) -> None:
        self._handlers.setdefault(event, []).append(handler)

    def emit(self, event: str, payload: object = None) -> None:
        for handler in self._handlers.get(event, []):
            handler(payload)


def _user_state(old: str, new: str) -> SimpleNamespace:
    return SimpleNamespace(old_state=old, new_state=new)


def _agent_state(new: str) -> SimpleNamespace:
    return SimpleNamespace(new_state=new)


def _transcript(is_final: bool = True, fast_path: bool = False) -> SimpleNamespace:
    return SimpleNamespace(is_final=is_final, fast_path=fast_path, transcript="hello")


def _tool_event(kind: str, name: str = "", call_id: str = "c1") -> SimpleNamespace:
    return SimpleNamespace(
        update=SimpleNamespace(
            type=kind,
            call_id=call_id,
            function_call=SimpleNamespace(name=name, call_id=call_id),
        )
    )


def test_configure_logging_sets_httpx_warning() -> None:
    """Verify httpx logger is set to WARNING."""
    configure_logging()
    assert logging.getLogger("httpx").level == logging.WARNING


def test_turn_latency_logs_one_line_per_turn(caplog) -> None:
    """Verify TurnLatencyTracker emits one formatted TURN_LATENCY line per speech_id."""
    session = MagicMock()
    tracker = TurnLatencyTracker(session)

    with caplog.at_level(logging.INFO, logger="speak2eat.latency"):
        tracker.record_metric(
            metrics.EOUMetrics(
                timestamp=1.0,
                end_of_utterance_delay=0.5,
                transcription_delay=0.35,
                on_user_turn_completed_delay=0.01,
                speech_id="sp-1",
            )
        )
        tracker.record_metric(
            metrics.LLMMetrics(
                label="openai.LLM",
                request_id="req-1",
                timestamp=1.2,
                duration=0.8,
                ttft=0.42,
                cancelled=False,
                completion_tokens=12,
                prompt_tokens=40,
                prompt_cached_tokens=0,
                total_tokens=52,
                tokens_per_second=15.0,
                speech_id="sp-1",
            )
        )
        tracker.record_metric(
            metrics.TTSMetrics(
                label="openai.TTS",
                request_id="req-2",
                timestamp=2.0,
                ttfb=1.15,
                duration=2.0,
                audio_duration=2.5,
                cancelled=False,
                characters_count=30,
                streamed=True,
                speech_id="sp-1",
            )
        )
        # Second sentence TTS chunk for the same turn must not log a duplicate line
        tracker.record_metric(
            metrics.TTSMetrics(
                label="openai.TTS",
                request_id="req-3",
                timestamp=3.0,
                ttfb=0.90,
                duration=1.5,
                audio_duration=2.0,
                cancelled=False,
                characters_count=20,
                streamed=True,
                speech_id="sp-1",
            )
        )

    lines = [r.message for r in caplog.records if "TURN_LATENCY" in r.message]
    assert len(lines) == 1
    assert "speech_id=sp-1" in lines[0]
    assert "eou_to_stt_ms=350" in lines[0]
    assert "stt_to_llm_ms=420" in lines[0]
    assert "llm_to_audio_ms=1150" in lines[0]
    assert "total_ms=1920" in lines[0]


@pytest.mark.asyncio
async def test_no_filler_when_reply_arrives_before_threshold() -> None:
    """No filler is spoken if TTS starts before the holding-line threshold."""
    session = _FakeSession()
    tracker = TurnLatencyTracker(session, threshold_ms=50, cooldown_turns=0)
    tracker.attach()

    session.emit("user_state_changed", _user_state("listening", "speaking"))
    session.emit("user_state_changed", _user_state("speaking", "listening"))
    session.emit("user_input_transcribed", _transcript(is_final=True))
    await asyncio.sleep(0.01)
    session.emit("agent_state_changed", _agent_state("speaking"))
    await asyncio.sleep(0.06)

    session.say.assert_not_called()
    await tracker.aclose()


@pytest.mark.asyncio
async def test_filler_fires_once_per_turn_with_no_chat_ctx(caplog) -> None:
    """Filler fires once after threshold, is interruptible, and is excluded from chat ctx."""
    session = _FakeSession()
    tracker = TurnLatencyTracker(session, threshold_ms=15, cooldown_turns=0, rng=random.Random(1))
    tracker.attach()

    with caplog.at_level(logging.INFO, logger="speak2eat.latency"):
        session.emit("user_state_changed", _user_state("listening", "speaking"))
        session.emit("user_state_changed", _user_state("speaking", "listening"))
        session.emit("user_input_transcribed", _transcript(is_final=True))
        await asyncio.sleep(0.04)
        # Re-emitting a second final transcript in the same turn must not fire again
        session.emit("user_input_transcribed", _transcript(is_final=True))
        await asyncio.sleep(0.04)

    assert session.say.call_count == 1
    args, kwargs = session.say.call_args
    assert args[0] in FILLER_POOLS["plain"]["general"]
    assert kwargs["allow_interruptions"] is True
    assert kwargs["add_to_chat_ctx"] is False
    assert any("HOLDING_LINE pool=general" in r.message for r in caplog.records)
    await tracker.aclose()


@pytest.mark.asyncio
async def test_no_filler_without_final_transcript() -> None:
    """A bare VAD speaking->listening blip without a final transcript never triggers a filler."""
    session = _FakeSession()
    tracker = TurnLatencyTracker(session, threshold_ms=15, cooldown_turns=0)
    tracker.attach()

    session.emit("user_state_changed", _user_state("listening", "speaking"))
    session.emit("user_state_changed", _user_state("speaking", "listening"))
    session.emit("user_input_transcribed", _transcript(is_final=False))
    await asyncio.sleep(0.04)

    session.say.assert_not_called()
    await tracker.aclose()


@pytest.mark.asyncio
async def test_no_filler_on_fast_path_turn() -> None:
    """Guard / fast-path turns never play a holding line."""
    session = _FakeSession()
    tracker = TurnLatencyTracker(session, threshold_ms=15, cooldown_turns=0)
    tracker.attach()

    session.emit("user_state_changed", _user_state("listening", "speaking"))
    session.emit("user_state_changed", _user_state("speaking", "listening"))
    session.emit("user_input_transcribed", _transcript(is_final=True, fast_path=True))
    await asyncio.sleep(0.04)
    session.say.assert_not_called()

    # Also test explicit mark_fast_path()
    session.emit("user_state_changed", _user_state("listening", "speaking"))
    session.emit("user_state_changed", _user_state("speaking", "listening"))
    session.emit("user_input_transcribed", _transcript(is_final=True))
    tracker.mark_fast_path()
    await asyncio.sleep(0.04)
    session.say.assert_not_called()
    await tracker.aclose()


@pytest.mark.asyncio
async def test_no_back_to_back_repeat_and_cooldown_respected() -> None:
    """Same phrase never repeats back to back, and cooldown skips the next turn."""
    session = _FakeSession()
    tracker = TurnLatencyTracker(
        session,
        threshold_ms=10,
        cooldown_turns=1,
        rng=random.Random(42),
    )
    tracker.attach()

    # Turn 1: fires
    session.emit("user_state_changed", _user_state("listening", "speaking"))
    session.emit("user_state_changed", _user_state("speaking", "listening"))
    session.emit("user_input_transcribed", _transcript(is_final=True))
    await asyncio.sleep(0.05)
    assert session.say.call_count == 1
    first_phrase = session.say.call_args.args[0]

    # Turn 2: skipped due to cooldown_turns=1
    session.emit("user_state_changed", _user_state("listening", "speaking"))
    session.emit("user_state_changed", _user_state("speaking", "listening"))
    session.emit("user_input_transcribed", _transcript(is_final=True))
    await asyncio.sleep(0.05)
    assert session.say.call_count == 1

    # Turn 3: fires again with a different phrase
    session.emit("user_state_changed", _user_state("listening", "speaking"))
    session.emit("user_state_changed", _user_state("speaking", "listening"))
    session.emit("user_input_transcribed", _transcript(is_final=True))
    await asyncio.sleep(0.05)
    assert session.say.call_count == 2
    second_phrase = session.say.call_args.args[0]
    assert second_phrase != first_phrase
    await tracker.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name,expected_pool", list(TOOL_TO_POOL.items()))
async def test_tool_name_selects_expected_pool(tool_name: str, expected_pool: str) -> None:
    """Each mapped tool name selects its domain-specific phrase pool."""
    session = _FakeSession()
    tracker = TurnLatencyTracker(session, threshold_ms=15, cooldown_turns=0, rng=random.Random(0))
    tracker.attach()

    session.emit("user_state_changed", _user_state("listening", "speaking"))
    session.emit("user_state_changed", _user_state("speaking", "listening"))
    session.emit("user_input_transcribed", _transcript(is_final=True))
    session.emit("tool_execution_updated", _tool_event("tool_call_started", name=tool_name))
    await asyncio.sleep(0.04)

    assert session.say.call_count == 1
    spoken = session.say.call_args.args[0]
    assert spoken in FILLER_POOLS["plain"][expected_pool]
    await tracker.aclose()


@pytest.mark.asyncio
async def test_filler_cancelled_when_user_speaks_again_or_agent_speaks() -> None:
    """Pending filler timer is cancelled if user speaks real words or agent starts speaking."""
    session = _FakeSession()
    tracker = TurnLatencyTracker(session, threshold_ms=40, cooldown_turns=0)
    tracker.attach()

    # Cancelled by user speaking real non-empty words
    session.emit("user_state_changed", _user_state("listening", "speaking"))
    session.emit("user_state_changed", _user_state("speaking", "listening"))
    session.emit("user_input_transcribed", _transcript(is_final=True))
    await asyncio.sleep(0.01)
    session.emit("user_state_changed", _user_state("listening", "speaking"))
    session.emit("user_input_transcribed", _transcript(is_final=False))
    await asyncio.sleep(0.05)
    session.say.assert_not_called()

    # Cancelled when session already has current_speech active
    session.emit("user_state_changed", _user_state("speaking", "listening"))
    session.emit("user_input_transcribed", _transcript(is_final=True))
    session.current_speech = object()
    await asyncio.sleep(0.06)
    session.say.assert_not_called()
    await tracker.aclose()


@pytest.mark.asyncio
async def test_noise_blip_does_not_cancel_pending_filler() -> None:
    """A bare VAD listening->speaking blip with no transcript text does not cancel the filler."""
    session = _FakeSession()
    tracker = TurnLatencyTracker(session, threshold_ms=25, cooldown_turns=0, rng=random.Random(0))
    tracker.attach()

    session.emit("user_state_changed", _user_state("listening", "speaking"))
    session.emit("user_state_changed", _user_state("speaking", "listening"))
    session.emit("user_input_transcribed", _transcript(is_final=True))
    await asyncio.sleep(0.005)
    # Noise blip: VAD flips to speaking and back with empty transcript
    session.emit("user_state_changed", _user_state("listening", "speaking"))
    session.emit("user_state_changed", _user_state("speaking", "listening"))
    session.emit("user_input_transcribed", SimpleNamespace(is_final=True, transcript="   "))
    await asyncio.sleep(0.04)

    assert session.say.call_count == 1
    await tracker.aclose()


@pytest.mark.asyncio
async def test_generate_reply_interrupts_unplayed_filler_handle() -> None:
    """If generate_reply is created before the filler becomes audible, the filler handle is interrupted."""
    session = _FakeSession()
    gate = asyncio.Event()

    class _FakeHandle:
        def __init__(self) -> None:
            self.interrupted = False

        def interrupt(self) -> None:
            self.interrupted = True
            gate.set()

        def done(self) -> bool:
            return self.interrupted

        def __await__(self):
            return gate.wait().__await__()

    handle = _FakeHandle()
    session.say = MagicMock(return_value=handle)

    tracker = TurnLatencyTracker(session, threshold_ms=10, cooldown_turns=0, rng=random.Random(0))
    tracker.attach()

    session.emit("user_state_changed", _user_state("listening", "speaking"))
    session.emit("user_state_changed", _user_state("speaking", "listening"))
    session.emit("user_input_transcribed", _transcript(is_final=True))
    await asyncio.sleep(0.025)
    assert session.say.call_count == 1
    assert not handle.interrupted

    session.emit("speech_created", SimpleNamespace(source="generate_reply"))
    await asyncio.sleep(0.01)
    assert handle.interrupted is True
    await tracker.aclose()


@pytest.mark.asyncio
async def test_unknown_tool_falls_back_to_general_pool() -> None:
    """An unmapped tool name falls back to the general phrase pool."""
    session = _FakeSession()
    tracker = TurnLatencyTracker(session, threshold_ms=15, cooldown_turns=0, rng=random.Random(0))
    tracker.attach()

    session.emit("user_state_changed", _user_state("listening", "speaking"))
    session.emit("user_state_changed", _user_state("speaking", "listening"))
    session.emit("user_input_transcribed", _transcript(is_final=True))
    session.emit("tool_execution_updated", _tool_event("tool_call_started", name="unmapped_tool"))
    await asyncio.sleep(0.04)

    assert session.say.call_count == 1
    assert session.say.call_args.args[0] in FILLER_POOLS["plain"]["general"]
    await tracker.aclose()


@pytest.mark.asyncio
async def test_timer_task_cleaned_up_on_close() -> None:
    """Closing the session or calling aclose() cancels and clears the timer task."""
    session = _FakeSession()
    tracker = TurnLatencyTracker(session, threshold_ms=500, cooldown_turns=0)
    tracker.attach()

    session.emit("user_state_changed", _user_state("listening", "speaking"))
    session.emit("user_state_changed", _user_state("speaking", "listening"))
    session.emit("user_input_transcribed", _transcript(is_final=True))
    task = tracker._holding_task
    assert task is not None and not task.done()

    await tracker.aclose()
    assert task.done()
    assert tracker._holding_task is None
    session.say.assert_not_called()
