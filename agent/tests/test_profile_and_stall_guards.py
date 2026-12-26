"""Tests for profile loading/refresh, conflict detection, stall guards, tool timeouts, and leftover filters."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest

from chat_handler import (
    CHAT_PROFILE_UNAVAILABLE_REPLY,
    CHAT_STALLED_RETRY_REPLY,
    ChatSessionController,
)
from gate import CheckoutState
from guard import detect_diet_conflict_in_request, looks_like_deferred_action
from limits import AgentLimitsConfig, SessionLimitsController
from recommender import TasteProfile
from session import PROFILE_UNAVAILABLE_LINE, STALLED_SEARCH_RETRY_LINE, Speak2EatAgent
from tools import MockFoodProvider, ToolDispatcher


class _FakePublisher:
    def __init__(self) -> None:
        self.replies: list[str] = []

    async def publish_chat_reply(
        self,
        *,
        session_id: str,
        in_reply_to: str,
        text: str,
        message_id: str | None = None,
        final: bool = True,
    ) -> str:
        self.replies.append(text)
        return message_id or "reply-1"


class _FakeHandle:
    def __init__(self, chat_items: list[Any]) -> None:
        self.chat_items = chat_items

    async def wait_for_playout(self) -> None:
        return None


class _QueuedSession:
    def __init__(self, responses: list[list[Any]]) -> None:
        self._responses = list(responses)
        self.calls: list[str] = []

    def generate_reply(self, *, user_input: str, input_modality: str = "text") -> _FakeHandle:
        self.calls.append(user_input)
        items = self._responses.pop(0) if self._responses else []
        return _FakeHandle(items)


@pytest.mark.asyncio
async def test_profile_never_loaded_blocks_add_to_cart_and_recommendations() -> None:
    provider = MockFoodProvider(include_fixtures=False)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state, taste_profile=TasteProfile(), profile_loaded=False)

    await dispatcher.call("get_menu", {"restaurant_id": "rest-sagar"})
    add_res = await dispatcher.call("add_to_cart", {"item_id": "idli-sambar", "quantity": 1})
    assert "couldn't be loaded" in add_res.lower()
    assert (await provider.get_cart())["items"] == []

    rec_res = await dispatcher.call("get_recommendations", {"new_only": "restaurants"})
    assert "couldn't be loaded" in rec_res.lower()
    assert "restaurant_id=" not in rec_res

    # ChatSessionController also returns profile_unavailable without calling the LLM
    async def fail_refresh() -> tuple[TasteProfile, str | None, bool]:
        return TasteProfile(), None, False

    agent = Speak2EatAgent(
        instructions="test",
        provider=provider,
        checkout_state=state,
        profile_loaded=False,
        profile_refresh_fn=fail_refresh,
    )
    session = _QueuedSession([])
    pub = _FakePublisher()
    limits = SessionLimitsController(AgentLimitsConfig.from_env(), user_id="user-1")
    controller = ChatSessionController(
        session=session,
        agent=agent,
        checkout_state=state,
        publisher=pub,  # type: ignore[arg-type]
        limits=limits,
    )
    status = await controller.handle_chat(
        {"type": "chat", "session_id": "sess-1", "message_id": "m-1", "text": "Suggest dinner"}
    )
    assert status == "profile_unavailable"
    assert pub.replies[-1] == CHAT_PROFILE_UNAVAILABLE_REPLY
    assert session.calls == []


@pytest.mark.asyncio
async def test_profile_refresh_updates_instructions_and_keeps_last_on_failure() -> None:
    provider = MockFoodProvider(include_fixtures=False)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    calls = 0

    async def refresh_fn() -> tuple[TasteProfile, str | None, bool]:
        nonlocal calls
        calls += 1
        if calls == 1:
            return TasteProfile(diet="veg", allergies=("dairy",)), None, True
        return TasteProfile(), None, False

    agent = Speak2EatAgent(
        instructions="initial",
        provider=provider,
        checkout_state=state,
        taste_profile=TasteProfile(diet="non_veg"),
        profile_loaded=True,
        profile_refresh_fn=refresh_fn,
    )
    agent.apply_transcript_safety_filters("I'm allergic to peanuts.")

    # Refresh 1 succeeds -> updates diet to veg, keeps session-only peanuts allergy
    ok1 = await agent.refresh_profile()
    assert ok1 is True
    assert agent._dispatcher.taste_profile.diet == "veg"
    assert "dairy" in agent._dispatcher.taste_profile.allergies
    assert "peanuts" in agent._dispatcher.taste_profile.allergies
    assert "diet=veg" in agent.instructions

    # Refresh 2 fails -> MUST keep last loaded profile (veg + dairy + peanuts)
    ok2 = await agent.refresh_profile()
    assert ok2 is True
    assert agent.profile_loaded is True
    assert agent._dispatcher.taste_profile.diet == "veg"
    assert "dairy" in agent._dispatcher.taste_profile.allergies
    assert "peanuts" in agent._dispatcher.taste_profile.allergies


def test_diet_conflict_detected_for_chicken_wings_on_veg_profile() -> None:
    note = detect_diet_conflict_in_request("I want spicy chicken wings", "veg")
    assert note is not None
    assert "veg" in note.lower()
    assert "chicken" in note.lower()
    assert detect_diet_conflict_in_request("I want spicy paneer tikka", "veg") is None
    assert looks_like_deferred_action("I'll find that, one moment.") is True


@pytest.mark.asyncio
async def test_chat_retries_deferred_reply_without_tool_and_allows_after_tool() -> None:
    provider = MockFoodProvider(include_fixtures=False)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    agent = Speak2EatAgent(instructions="test", provider=provider, checkout_state=state)
    pub = _FakePublisher()
    limits = SessionLimitsController(AgentLimitsConfig.from_env(), user_id="user-1")

    stalling = SimpleNamespace(role="assistant", text_content="I'll find that, one moment.", content=["I'll find that, one moment."])
    tool_out = SimpleNamespace(type="function_call_output", role="tool", output="id: rest-sagar | Sagar Ratna | South Indian")
    good_after_tool = SimpleNamespace(
        role="assistant",
        text_content="I checked in one moment: Sagar Ratna serves South Indian.",
        content=["I checked in one moment: Sagar Ratna serves South Indian."],
    )

    # Case 1: stalling with NO tool call -> retries once in same turn and returns real result
    session1 = _QueuedSession([[stalling], [tool_out, good_after_tool]])
    ctrl1 = ChatSessionController(session=session1, agent=agent, checkout_state=state, publisher=pub, limits=limits)  # type: ignore[arg-type]
    res1 = await ctrl1.handle_chat({"type": "chat", "session_id": "sess-1", "message_id": "m-1", "text": "Find South Indian"})
    assert res1 == "replied"
    assert len(session1.calls) == 2
    assert "Sagar Ratna" in pub.replies[-1]

    # Case 2: normal reply containing "one moment" AFTER a tool call is NOT blocked and NOT retried
    session2 = _QueuedSession([[tool_out, good_after_tool]])
    ctrl2 = ChatSessionController(session=session2, agent=agent, checkout_state=state, publisher=pub, limits=limits)  # type: ignore[arg-type]
    res2 = await ctrl2.handle_chat({"type": "chat", "session_id": "sess-1", "message_id": "m-2", "text": "Find South Indian again"})
    assert res2 == "replied"
    assert len(session2.calls) == 1
    assert "one moment" in pub.replies[-1]

    # Case 3: stalls twice without calling any tool -> returns retry message instead of stalling phrase
    session3 = _QueuedSession([[stalling], [stalling]])
    ctrl3 = ChatSessionController(session=session3, agent=agent, checkout_state=state, publisher=pub, limits=limits)  # type: ignore[arg-type]
    res3 = await ctrl3.handle_chat({"type": "chat", "session_id": "sess-1", "message_id": "m-3", "text": "Find biryani"})
    assert res3 == "replied"
    assert pub.replies[-1] == CHAT_STALLED_RETRY_REPLY


@pytest.mark.asyncio
async def test_voice_llm_node_checks_opening_sentence_only_and_allows_after_tool() -> None:
    provider = MockFoodProvider(include_fixtures=False)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    agent = Speak2EatAgent(instructions="test", provider=provider, checkout_state=state)

    async def _fake_stream(chunks: list[str]):
        for c in chunks:
            yield c

    # Stall opener with 0 tool calls -> replaced with STALLED_SEARCH_RETRY_LINE
    with patch("session.Agent.default.llm_node", return_value=_fake_stream(["I'll find that, one moment. ", "Extra text"])):
        out = [c async for c in agent.llm_node(None, [], None)]  # type: ignore[arg-type]
    assert out == [STALLED_SEARCH_RETRY_LINE]

    # Normal reply with "one moment" AFTER a tool call ran -> NOT blocked!
    agent._dispatcher._calls_this_turn = 1
    with patch("session.Agent.default.llm_node", return_value=_fake_stream(["Found it in one moment! ", "Sagar Ratna is open."])):
        out_ok = [c async for c in agent.llm_node(None, [], None)]  # type: ignore[arg-type]
    assert "".join(out_ok) == "Found it in one moment! Sagar Ratna is open."


@pytest.mark.asyncio
async def test_add_to_cart_timeout_checks_cart_before_retry() -> None:
    provider = MockFoodProvider(include_fixtures=False)
    await provider.add_to_cart("dosa-masala", 1)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    agent = Speak2EatAgent(
        instructions="test",
        provider=provider,
        checkout_state=state,
        tool_timeout_seconds=0.05,
    )

    async def slow_call(tool_name: str, raw_args: dict[str, Any] | None = None) -> str:
        await asyncio.sleep(0.2)
        return "ok"

    agent._dispatcher.call = slow_call  # type: ignore[method-assign]
    out = await agent._call_tool("add_to_cart", {"item_id": "dosa-masala", "quantity": 1}, cart_mutated=True)
    assert "timed out" in out.lower()
    assert "nothing is added twice" in out.lower()
    assert "Masala Dosa x1" in out

    out_read = await agent._call_tool("search_restaurants", {"query": "dosa"}, cart_mutated=False)
    assert "timed out" in out_read.lower()
    assert "offer to retry" in out_read.lower()


@pytest.mark.asyncio
async def test_leftover_filters_cleared_on_reset_after_order_and_fresh_mood() -> None:
    provider = MockFoodProvider(include_fixtures=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")

    async def empty_orders() -> list[dict[str, Any]]:
        return []

    dispatcher = ToolDispatcher(provider, state, on_get_order_history=empty_orders)
    await dispatcher.call(
        "get_recommendations",
        {
            "new_only": "restaurants",
            "restaurant_count": 2,
            "dishes_per_restaurant": 1,
            "cuisine": "Chinese",
            "spice": "high",
        },
    )
    assert dispatcher._active_rec_request
    assert dispatcher._offered_restaurant_ids

    # Fresh mood call clears leftover structured filters instead of keeping Chinese/high-spice
    await dispatcher.call("get_recommendations", {"mood": "comfort"})
    assert dispatcher._active_rec_request == {}
    assert dispatcher._offered_restaurant_ids == set()

    # Set again, then verify reset_after_order clears everything
    await dispatcher.call("get_recommendations", {"new_only": "restaurants", "restaurant_count": 2})
    assert dispatcher._active_rec_request
    agent = Speak2EatAgent(instructions="test", provider=provider, checkout_state=state)
    agent._dispatcher._active_rec_request = {"cuisine": "Chinese"}
    agent._dispatcher._offered_restaurant_ids = {"rest_wok"}
    agent._dispatcher._last_searched_restaurants = [{"id": "rest_wok"}]
    await agent.reset_after_order()
    assert agent._dispatcher._active_rec_request == {}
    assert agent._dispatcher._offered_restaurant_ids == set()
    assert agent._dispatcher._last_searched_restaurants == []


@pytest.mark.asyncio
async def test_voice_path_awaits_profile_refresh_before_reply_and_add_to_cart() -> None:
    """In voice, profile change just before a turn is applied BEFORE reply generation and add_to_cart."""
    provider = MockFoodProvider(include_fixtures=False)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    events: list[str] = []
    current_diet = "non_veg"

    async def refresh_fn() -> tuple[TasteProfile, str | None, bool]:
        await asyncio.sleep(0.02)
        events.append(f"refreshed:{current_diet}")
        return TasteProfile(diet=current_diet), None, True

    agent = Speak2EatAgent(
        instructions="initial",
        provider=provider,
        checkout_state=state,
        taste_profile=TasteProfile(diet="non_veg"),
        profile_loaded=True,
        profile_refresh_fn=refresh_fn,
    )

    # Profile changes to veg just before the user's voice turn
    current_diet = "veg"
    agent.reset_turn()

    captured_ctx: list[Any] = []

    async def _fake_llm(_self: Any, ctx: Any, _tools: Any, _settings: Any):
        events.append(f"llm_called:{agent._dispatcher.taste_profile.diet}")
        captured_ctx.append(ctx)
        yield "Your saved diet is vegetarian, so I can suggest paneer tikka instead."

    fake_ctx = SimpleNamespace(
        items=[SimpleNamespace(role="user", text_content="Give me spicy chicken wings", content=["Give me spicy chicken wings"])]
    )
    with patch("session.Agent.default.llm_node", side_effect=_fake_llm):
        out = [c async for c in agent.llm_node(fake_ctx, [], None)]  # type: ignore[arg-type]

    # Refresh MUST finish before LLM is called (no fire-and-forget race)
    assert events == ["refreshed:veg", "llm_called:veg"]
    assert "diet=veg" in agent.instructions
    assert "vegetarian" in "".join(out).lower()
    # Conflict note MUST be injected into the voice turn context before LLM generates reply
    injected_content = captured_ctx[0].items[0].content
    assert any("conflicts with 'chicken'" in str(part).lower() for part in injected_content)

    # add_to_cart MUST also refresh the profile and block non-veg items
    await agent._dispatcher.call("get_menu", {"restaurant_id": "rest-punjab"})
    add_out = await agent._call_tool("add_to_cart", {"item_id": "butter-chicken", "quantity": 1}, cart_mutated=True)
    assert "cannot add" in add_out.lower()
    assert "veg" in add_out.lower()
    assert (await provider.get_cart())["items"] == []


@pytest.mark.asyncio
async def test_voice_path_blocks_llm_when_profile_never_loaded() -> None:
    """In voice, if profile has never loaded, llm_node returns PROFILE_UNAVAILABLE_LINE without calling LLM."""
    provider = MockFoodProvider(include_fixtures=False)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    llm_called = False

    async def fail_refresh() -> tuple[TasteProfile, str | None, bool]:
        return TasteProfile(), None, False

    agent = Speak2EatAgent(
        instructions="initial",
        provider=provider,
        checkout_state=state,
        profile_loaded=False,
        profile_refresh_fn=fail_refresh,
    )

    async def _fake_llm(_self: Any, _ctx: Any, _tools: Any, _settings: Any):
        nonlocal llm_called
        llm_called = True
        yield "Here is Butter Chicken."

    with patch("session.Agent.default.llm_node", side_effect=_fake_llm):
        out = [c async for c in agent.llm_node(None, [], None)]  # type: ignore[arg-type]

    assert out == [PROFILE_UNAVAILABLE_LINE]
    assert llm_called is False

