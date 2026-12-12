"""Tests for spoken error fallback behavior in Speak2EatAgent."""

from __future__ import annotations

import pytest
from livekit.agents import Agent, ModelSettings, llm

from session import FALLBACK_ERROR_LINE, Speak2EatAgent


class _BoomProvider:
    provider_name = "mock"
    label = "Swiggy (mock)"

    async def get_cart(self) -> dict[str, object]:
        return {
            "provider": "mock",
            "items": [],
            "subtotal_paise": 0,
            "fees_paise": 0,
            "total_paise": 0,
        }


@pytest.mark.asyncio
async def test_call_tool_unexpected_exception_returns_fallback_message() -> None:
    agent = Speak2EatAgent(instructions="test", provider=_BoomProvider())  # type: ignore[arg-type]

    async def _boom(_name: str, _args: object) -> str:
        raise RuntimeError("network timeout")

    agent._dispatcher.call = _boom  # type: ignore[method-assign]
    result = await agent._call_tool("search_restaurants", {"query": "dosa"})
    assert result.startswith("Tool error:")
    assert "try again" in result.lower()


@pytest.mark.asyncio
async def test_llm_node_exception_yields_fallback_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = Speak2EatAgent(instructions="test", provider=_BoomProvider())  # type: ignore[arg-type]

    async def _failing_llm_node(*_args: object, **_kwargs: object):
        raise RuntimeError("upstream 500")
        yield ""  # pragma: no cover

    monkeypatch.setattr(Agent.default, "llm_node", _failing_llm_node)
    chunks = [
        c
        async for c in agent.llm_node(
            llm.ChatContext(), [], ModelSettings()
        )
    ]
    assert chunks == [FALLBACK_ERROR_LINE]


@pytest.mark.asyncio
async def test_llm_node_empty_output_yields_fallback_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = Speak2EatAgent(instructions="test", provider=_BoomProvider())  # type: ignore[arg-type]

    async def _empty_llm_node(*_args: object, **_kwargs: object):
        if False:
            yield ""

    monkeypatch.setattr(Agent.default, "llm_node", _empty_llm_node)
    chunks = [
        c
        async for c in agent.llm_node(
            llm.ChatContext(), [], ModelSettings()
        )
    ]
    assert chunks == [FALLBACK_ERROR_LINE]
