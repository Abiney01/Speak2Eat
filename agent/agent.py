"""Voice agent session wiring and LiveKit worker entrypoint."""

import asyncio
import json
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from livekit.agents import (
    Agent,
    AgentSession,
    JobContext,
    WorkerOptions,
    cli,
    metrics,
    tokenize,
    tts,
)
from livekit.plugins import openai, silero

from gate import CheckoutState
from latency import TurnLatencyTracker, configure_logging
from limits import (
    AgentLimitsConfig,
    SessionLimitsController,
    monitor_session_timeouts,
)
from prompts import SYSTEM_PROMPT

logger = logging.getLogger("speak2eat.agent")
AGENT_NAME = "speak2eat-agent"

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
configure_logging()

INITIAL_DISH_KEYWORDS = [
    "paneer",
    "parotta",
    "biryani",
    "dosa",
    "tikka",
    "masala",
    "thali",
    "idli",
    "vada",
    "naan",
    "tandoori",
    "korma",
]


def create_session(limits_config: AgentLimitsConfig | None = None) -> AgentSession:
    """Create and configure the LiveKit AgentSession."""
    cfg = limits_config or AgentLimitsConfig.from_env()
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    chat_model = os.getenv("OPENAI_CHAT_MODEL", "").strip()
    stt_model = os.getenv("OPENAI_STT_MODEL", "gpt-transcribe").strip()

    stt = (
        openai.STT(
            model=stt_model,
            language="en",
            keywords=INITIAL_DISH_KEYWORDS,
        )
        if api_key
        else None
    )
    llm = (
        openai.LLM(
            model=chat_model,
            max_retries=0,
            max_completion_tokens=cfg.llm_max_output_tokens,
        )
        if (api_key and chat_model)
        else None
    )

    kokoro_tts = openai.TTS(
        model="kokoro",
        voice=os.getenv("KOKORO_VOICE", "af_alloy"),
        api_key="not-needed",
        base_url=os.getenv("KOKORO_BASE_URL", "http://localhost:8880/v1"),
        response_format="wav",
    )

    return AgentSession(
        vad=silero.VAD.load(),
        stt=stt,
        llm=llm,
        tts=tts.StreamAdapter(
            tts=kokoro_tts,
            sentence_tokenizer=tokenize.basic.SentenceTokenizer(),
        ),
        allow_interruptions=True,
        min_interruption_duration=0.4,
        min_interruption_words=0,
        resume_false_interruption=False,
    )


def _parse_dispatch_metadata(raw: str) -> tuple[str, str, str]:
    """Extract authenticated user_id, session_id, and room from job dispatch metadata."""
    if not raw:
        return "", "", ""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return "", "", ""
    if not isinstance(data, dict):
        return "", "", ""
    user_id = data.get("user_id")
    session_id = data.get("session_id")
    room = data.get("room")
    return (
        user_id if isinstance(user_id, str) else "",
        session_id if isinstance(session_id, str) else "",
        room if isinstance(room, str) else "",
    )


def should_accept_data_message(
    sender_identity: str | None,
    expected_user_id: str,
) -> bool:
    """Return True only when a data message comes from the authenticated user."""
    return bool(expected_user_id and sender_identity and sender_identity == expected_user_id)


async def entrypoint(ctx: JobContext) -> None:
    """Join a LiveKit room, speak a short greeting via Kokoro, and enforce session limits."""
    await ctx.connect()
    expected_user_id, session_id, room_name = _parse_dispatch_metadata(ctx.job.metadata)
    room_name = room_name or getattr(ctx.room, "name", "") or ""
    checkout_state = CheckoutState(user_id=expected_user_id, session_id=session_id)
    limits_config = AgentLimitsConfig.from_env()
    limits = SessionLimitsController(
        limits_config,
        user_id=expected_user_id,
        session_id=session_id,
        room=room_name,
    )

    def _on_data_received(packet: object) -> None:
        participant = getattr(packet, "participant", None)
        sender_identity = getattr(participant, "identity", None)
        if not should_accept_data_message(sender_identity, checkout_state.user_id):
            logger.warning(
                "Ignored data message from unauthorized participant=%r",
                sender_identity,
            )
            return

    ctx.room.on("data_received", _on_data_received)

    session = create_session(limits_config)

    async def _end_with_line(closing_line: str) -> None:
        if limits.ended:
            return
        limits.ended = True
        try:
            await session.say(closing_line, allow_interruptions=False)
        except (RuntimeError, OSError) as exc:
            logger.warning("Failed to speak closing line: %s", type(exc).__name__)
        await limits.release_slot()
        await ctx.room.disconnect()

    def _on_user_input(event: object) -> None:
        if getattr(event, "is_final", False) and not limits.ended:
            closing = limits.record_turn()
            if closing is not None:
                asyncio.create_task(_end_with_line(closing))

    def _on_metrics(event: object) -> None:
        metric = getattr(event, "metrics", event)
        if isinstance(metric, metrics.LLMMetrics) and not metric.cancelled:
            tokens = int(getattr(metric, "total_tokens", 0) or 0)
            closing = limits.record_llm_tokens(tokens)
            if closing is not None:
                asyncio.create_task(_end_with_line(closing))
            elif tokens > 0:
                async def _check_daily() -> None:
                    daily_closing = await limits.report_daily_tokens(tokens)
                    if daily_closing is not None:
                        await _end_with_line(daily_closing)
                asyncio.create_task(_check_daily())

    def _on_disconnected(*_args: object) -> None:
        if not limits.ended:
            limits.ended = True
            asyncio.create_task(limits.release_slot())

    session.on("user_input_transcribed", _on_user_input)
    session.on("metrics_collected", _on_metrics)
    ctx.room.on("disconnected", _on_disconnected)
    ctx.room.on("participant_disconnected", _on_disconnected)

    TurnLatencyTracker(session).attach()
    timeout_task = asyncio.create_task(monitor_session_timeouts(limits, _end_with_line))
    try:
        await session.start(
            agent=Agent(instructions=SYSTEM_PROMPT),
            room=ctx.room,
        )
        await session.say(
            "Hi! What would you like to eat today?",
            allow_interruptions=True,
        )
    finally:
        timeout_task.cancel()
        if not limits.ended:
            limits.ended = True
            await limits.release_slot()


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint, agent_name=AGENT_NAME))
