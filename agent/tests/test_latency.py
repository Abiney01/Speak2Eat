"""Unit tests for per-turn latency logging."""

import logging
from unittest.mock import MagicMock

from livekit.agents import metrics

from latency import TurnLatencyTracker, configure_logging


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
