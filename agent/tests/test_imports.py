"""Smoke tests for voice agent imports."""


def test_agent_imports() -> None:
    """Verify livekit.agents and plugins (openai, silero) import cleanly."""
    from livekit.agents import AgentSession
    from livekit.plugins import openai, silero

    assert AgentSession is not None
    assert openai.STT is not None
    assert openai.LLM is not None
    assert openai.TTS is not None
    assert silero.VAD is not None
