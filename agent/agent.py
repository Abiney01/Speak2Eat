"""Voice agent session wiring and LiveKit worker entrypoint."""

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
    tokenize,
    tts,
)
from livekit.plugins import openai, silero

from gate import CheckoutState
from latency import TurnLatencyTracker, configure_logging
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


def create_session() -> AgentSession:
    """Create and configure the LiveKit AgentSession."""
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
    llm = openai.LLM(model=chat_model, max_retries=0) if (api_key and chat_model) else None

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


def _parse_dispatch_metadata(raw: str) -> tuple[str, str]:
    """Extract authenticated user_id and session_id from job dispatch metadata."""
    if not raw:
        return "", ""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return "", ""
    if not isinstance(data, dict):
        return "", ""
    user_id = data.get("user_id")
    session_id = data.get("session_id")
    return (
        user_id if isinstance(user_id, str) else "",
        session_id if isinstance(session_id, str) else "",
    )


def should_accept_data_message(
    sender_identity: str | None,
    expected_user_id: str,
) -> bool:
    """Return True only when a data message comes from the authenticated user."""
    return bool(expected_user_id and sender_identity and sender_identity == expected_user_id)


async def entrypoint(ctx: JobContext) -> None:
    """Join a LiveKit room, speak a short greeting via Kokoro, and listen."""
    await ctx.connect()
    expected_user_id, session_id = _parse_dispatch_metadata(ctx.job.metadata)
    checkout_state = CheckoutState(user_id=expected_user_id, session_id=session_id)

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

    session = create_session()
    TurnLatencyTracker(session).attach()
    await session.start(
        agent=Agent(instructions=SYSTEM_PROMPT),
        room=ctx.room,
    )
    await session.say(
        "Hi! What would you like to eat today?",
        allow_interruptions=True,
    )


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint, agent_name=AGENT_NAME))
