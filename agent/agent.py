"""Voice agent session wiring and LiveKit worker entrypoint."""

import os
from pathlib import Path

from dotenv import load_dotenv
from livekit.agents import Agent, AgentSession, JobContext, WorkerOptions, cli
from livekit.plugins import openai, silero

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def create_session() -> AgentSession:
    """Create and configure the LiveKit AgentSession."""
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    chat_model = os.getenv("OPENAI_CHAT_MODEL", "").strip()
    stt_model = os.getenv("OPENAI_STT_MODEL", "gpt-transcribe").strip()

    stt = openai.STT(model=stt_model, language="en") if api_key else None
    llm = openai.LLM(model=chat_model) if (api_key and chat_model) else None

    return AgentSession(
        vad=silero.VAD.load(),
        stt=stt,
        llm=llm,
        tts=openai.TTS(
            model="kokoro",
            voice=os.getenv("KOKORO_VOICE", "af_alloy"),
            api_key="not-needed",
            base_url=os.getenv("KOKORO_BASE_URL", "http://localhost:8880/v1"),
            response_format="wav",
        ),
    )


async def entrypoint(ctx: JobContext) -> None:
    """Join a LiveKit room, speak a short greeting via Kokoro, and listen."""
    await ctx.connect()
    session = create_session()
    await session.start(
        agent=Agent(
            instructions="You are Speak2Eat, a helpful voice food ordering assistant. Keep replies short.",
        ),
        room=ctx.room,
    )
    await session.say(
        "Hello! Welcome to Speak to Eat. I am listening.",
        allow_interruptions=True,
    )


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))
