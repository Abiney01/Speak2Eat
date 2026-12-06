"""Unit tests for barge-in, context truncation, false-interruption recovery, and slow tools."""

from __future__ import annotations

import asyncio
import random
from types import SimpleNamespace

import pytest
from livekit import rtc
from livekit.agents.voice.generation import _AudioOutput, forward_generation
from livekit.agents.voice.io import AudioOutput, AudioOutputCapabilities
from livekit.agents.voice.speech_handle import SpeechHandle

from agent import Speak2EatAgent, create_session
from gate import render_cart_summary
from latency import FILLER_POOLS, TurnLatencyTracker


class _FakeSession:
    """Minimal fake AgentSession supporting .on(), .emit(), and .say()."""

    def __init__(self) -> None:
        self._handlers: dict[str, list] = {}
        self.agent_state: str = "listening"
        self.user_state: str = "listening"
        self.current_speech: object | None = None
        self.say_calls: list[tuple[str, dict]] = []
        self._next_handle: object | None = None

    def on(self, event: str, handler) -> None:
        self._handlers.setdefault(event, []).append(handler)

    def emit(self, event: str, payload: object = None) -> None:
        for handler in self._handlers.get(event, []):
            handler(payload)

    def say(self, text: str, **kwargs):
        self.say_calls.append((text, kwargs))
        if self._next_handle is not None:
            return self._next_handle
        fut: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        fut.set_result(None)
        return fut


class _FakeAudioOutput(AudioOutput):
    """Fake AudioOutput tracking clear_buffer() and returning a truncated transcript."""

    def __init__(self, synchronized_transcript: str) -> None:
        super().__init__(
            label="fake",
            capabilities=AudioOutputCapabilities(pause=True),
            sample_rate=24000,
        )
        self._synchronized_transcript = synchronized_transcript
        self.buffer_cleared = False
        self.captured_frames = 0

    async def capture_frame(self, frame: rtc.AudioFrame) -> None:
        await super().capture_frame(frame)
        self.captured_frames += 1

    def flush(self) -> None:
        super().flush()

    def clear_buffer(self) -> None:
        self.buffer_cleared = True
        self.on_playback_finished(
            playback_position=0.4,
            interrupted=True,
            synchronized_transcript=self._synchronized_transcript,
        )


@pytest.mark.asyncio
async def test_session_interruption_config_uses_vad_and_false_interruption_resume(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """create_session() configures VAD-only barge-in with false-interruption resume."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_CHAT_MODEL", raising=False)
    session = create_session()
    interruption = session.options.interruption
    assert interruption["enabled"] is True
    assert interruption["mode"] == "vad"
    assert interruption["min_duration"] == 0.4
    assert interruption["min_words"] == 0
    assert interruption["resume_false_interruption"] is True
    assert interruption["false_interruption_timeout"] == 1.5
    assert session.options.aec_warmup_duration == 0.5


@pytest.mark.asyncio
async def test_user_speech_interrupts_playout_and_clears_queued_speech() -> None:
    """Interrupting a session cuts off active playout and cancels queued speech handles."""
    active_handle = SpeechHandle.create(allow_interruptions=True)
    queued_handle = SpeechHandle.create(allow_interruptions=True)

    active_handle._authorize_generation()
    queued_handle._authorize_generation()
    active_handle.interrupt(source="audio_activity")
    queued_handle.interrupt(source="programmatic")

    assert active_handle.interrupted is True
    assert queued_handle.interrupted is True
    assert active_handle.done() is False  # not marked done yet
    active_handle._mark_generation_done()
    queued_handle._mark_generation_done()
    active_handle._mark_done()
    queued_handle._mark_done()
    assert active_handle.done() is True
    assert queued_handle.done() is True


@pytest.mark.asyncio
async def test_interrupted_reply_truncated_in_context() -> None:
    """Interrupted forward_generation keeps only synchronized_transcript, not full text."""
    speech_handle = SpeechHandle.create(allow_interruptions=True)
    audio_output = _FakeAudioOutput(synchronized_transcript="I found two")

    async def _audio_source():
        yield rtc.AudioFrame.create(24000, 1, 480)
        await asyncio.sleep(10)

    async def _text_source():
        yield "I found two restaurants near you."
        await asyncio.sleep(10)

    def _on_first_frame(fut: asyncio.Future, _audio_out: _AudioOutput | None) -> None:
        if not fut.done():
            fut.cancel()

    task = asyncio.create_task(
        forward_generation(
            speech_handle=speech_handle,
            audio_output=audio_output,
            text_output=None,
            audio_source=_audio_source(),
            text_source=_text_source(),
            on_first_frame=_on_first_frame,
            reconcile_playout_pause=lambda: None,
        )
    )
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    speech_handle.interrupt(source="audio_activity")
    out = await task

    assert audio_output.buffer_cleared is True
    assert out.played == "partial"
    assert out.forwarded_text == "I found two"


@pytest.mark.asyncio
async def test_filler_cancelled_and_interrupted_on_user_speech_start() -> None:
    """VAD user_state_changed->speaking cancels pending timer and interrupts active filler."""
    session = _FakeSession()
    gate = asyncio.Event()

    class _FakeFillerHandle:
        def __init__(self) -> None:
            self.interrupted = False

        def interrupt(self) -> None:
            self.interrupted = True
            gate.set()

        def done(self) -> bool:
            return self.interrupted

        def __await__(self):
            return gate.wait().__await__()

    handle = _FakeFillerHandle()
    session._next_handle = handle

    tracker = TurnLatencyTracker(
        session, threshold_ms=10, style="plain", cooldown_turns=0, rng=random.Random(0)
    )
    tracker.attach()

    session.emit("user_state_changed", SimpleNamespace(old_state="listening", new_state="speaking"))
    session.emit("user_state_changed", SimpleNamespace(old_state="speaking", new_state="listening"))
    session.emit("user_input_transcribed", SimpleNamespace(is_final=True, transcript="show biryani"))
    await asyncio.sleep(0.025)

    assert len(session.say_calls) == 1
    phrase, kwargs = session.say_calls[0]
    assert phrase in FILLER_POOLS["plain"]["general"]
    assert kwargs["allow_interruptions"] is True
    assert kwargs["add_to_chat_ctx"] is False
    assert handle.interrupted is False

    # User starts speaking again (even before STT produces any transcript)
    session.emit("user_state_changed", SimpleNamespace(old_state="listening", new_state="speaking"))
    await asyncio.sleep(0)
    assert handle.interrupted is True
    await tracker.aclose()


@pytest.mark.asyncio
async def test_noise_blip_recovers_pending_filler_with_fake_clock() -> None:
    """A VAD noise blip with an empty transcript re-arms the filler for the remaining delay."""
    now = [100.0]

    session = _FakeSession()
    tracker = TurnLatencyTracker(
        session,
        threshold_ms=30,
        style="plain",
        cooldown_turns=0,
        rng=random.Random(0),
        clock=lambda: now[0],
    )
    tracker.attach()

    session.emit("user_state_changed", SimpleNamespace(old_state="listening", new_state="speaking"))
    session.emit("user_state_changed", SimpleNamespace(old_state="speaking", new_state="listening"))
    session.emit("user_input_transcribed", SimpleNamespace(is_final=True, transcript="paneer tikka"))
    await asyncio.sleep(0.005)

    # Noise blip: speaking -> listening with empty transcript
    now[0] = 100.01
    session.emit("user_state_changed", SimpleNamespace(old_state="listening", new_state="speaking"))
    assert tracker._holding_task is None
    session.emit("user_state_changed", SimpleNamespace(old_state="speaking", new_state="listening"))
    session.emit("user_input_transcribed", SimpleNamespace(is_final=True, transcript="   "))
    assert tracker._holding_task is not None

    await asyncio.sleep(0.03)
    assert len(session.say_calls) == 1
    await tracker.aclose()


@pytest.mark.asyncio
async def test_slow_tool_emits_filler_then_result_then_reply() -> None:
    """When a tool call exceeds the threshold, order is: filler -> tool_result -> reply."""
    events: list[str] = []
    session = _FakeSession()
    original_say = session.say

    def _recording_say(text: str, **kwargs):
        events.append("filler")
        return original_say(text, **kwargs)

    session.say = _recording_say  # type: ignore[method-assign]
    tracker = TurnLatencyTracker(
        session, threshold_ms=15, style="plain", cooldown_turns=0, rng=random.Random(0)
    )
    tracker.attach()

    tool_done = asyncio.Event()

    async def _mock_slow_tool() -> dict:
        await tool_done.wait()
        events.append("tool_result")
        return {"items": [{"name": "Paneer Tikka", "quantity": 1}], "total": 250}

    session.emit("user_state_changed", SimpleNamespace(old_state="listening", new_state="speaking"))
    session.emit("user_state_changed", SimpleNamespace(old_state="speaking", new_state="listening"))
    session.emit("user_input_transcribed", SimpleNamespace(is_final=True, transcript="check cart"))
    session.emit(
        "tool_execution_updated",
        SimpleNamespace(
            update=SimpleNamespace(
                type="tool_call_started",
                call_id="c1",
                function_call=SimpleNamespace(name="get_cart", call_id="c1"),
            )
        ),
    )

    tool_task = asyncio.create_task(_mock_slow_tool())
    await asyncio.sleep(0.03)  # threshold passes while tool is still running
    tool_done.set()
    cart = await tool_task

    session.emit("speech_created", SimpleNamespace(source="generate_reply"))
    agent = Speak2EatAgent(instructions="test", cart=cart)
    reply = agent.verify_reply("Your cart has 1 Paneer Tikka, total rupees 250.")
    events.append("reply")

    assert events == ["filler", "tool_result", "reply"]
    assert session.say_calls[0][0] in FILLER_POOLS["plain"]["checkout_summary"]
    assert "250" in reply
    await tracker.aclose()


def test_unverified_cart_or_total_is_replaced() -> None:
    """Speak2EatAgent.verify_reply replaces mismatched totals or unverified cart items."""
    cart = {"items": [{"name": "Masala Dosa", "quantity": 2}], "total": 180}
    agent = Speak2EatAgent(instructions="test", cart=cart)

    bad_total = agent.verify_reply("Your total is rupees 999.")
    assert bad_total == render_cart_summary(cart)

    bad_item = agent.verify_reply("Your cart has 1 Butter Chicken.")
    assert bad_item == render_cart_summary(cart)

    good_reply = agent.verify_reply("Your cart has 2 Masala Dosa, total rupees 180.")
    assert good_reply == "Your cart has 2 Masala Dosa, total rupees 180."
