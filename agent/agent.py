"""Voice agent session wiring."""

import os

from livekit.agents import AgentSession
from livekit.plugins import openai, silero


def create_session() -> AgentSession:
    """Create and configure the LiveKit AgentSession."""
    return AgentSession(
        vad=silero.VAD.load(),
        # Verify: model name and keyword-hint support in your installed plugin version
        stt=openai.STT(model=os.environ["OPENAI_STT_MODEL"], language="en"),
        llm=openai.LLM(model=os.environ["OPENAI_CHAT_MODEL"]),
        tts=openai.TTS(
            model="kokoro",
            voice=os.getenv("KOKORO_VOICE", "af_alloy"),
            api_key="not-needed",
            base_url=os.getenv("KOKORO_BASE_URL", "http://localhost:8880/v1"),
            response_format="wav",
        ),
    )
