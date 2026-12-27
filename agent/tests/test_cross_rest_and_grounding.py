"""Tests for cross-restaurant similar-dish offers, wings false positive, not-found dishes, and turn tool logs."""

from __future__ import annotations

import logging
from typing import Any

import pytest

from gate import CheckoutState
from guard import detect_diet_conflict_in_request
from recommender import TasteProfile
from settings import get_agent_settings
from tools import MockFoodProvider, ToolDispatcher


@pytest.mark.asyncio
async def test_cross_restaurant_paneer_tikka_offers_jain_paneer_tikka_and_adds_on_yes() -> None:
    provider = MockFoodProvider(include_fixtures=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state, taste_profile=TasteProfile(diet="veg"))

    # Cart has an item from Amritsar Courtyard
    await dispatcher.call("get_menu", {"restaurant_id": "rest_punjab"})
    await dispatcher.call("add_to_cart", {"item_id": "pun_01", "quantity": 1})

    # User asks for Punjab Grill's Paneer Tikka
    await dispatcher.call("get_menu", {"restaurant_id": "rest-punjab"})
    res = await dispatcher.call("add_to_cart", {"item_id": "paneer-tikka", "quantity": 1})
    assert "Jain paneer tikka" in res
    assert "id=pun_04" in res
    assert "Rs 250" in res
    assert "never offer to add items separately" in res.lower()
    assert "if the user says yes" in res.lower()

    # Saying yes -> add pun_04 directly without asking again
    dispatcher.reset_turn()
    added = await dispatcher.call("add_to_cart", {"item_id": "pun_04", "quantity": 1})
    assert "Jain paneer tikka" in added
    cart = await provider.get_cart()
    assert {i["id"] for i in cart["items"]} == {"pun_01", "pun_04"}


@pytest.mark.asyncio
async def test_cross_restaurant_similar_respects_allergy_and_requires_more_than_one_word() -> None:
    provider = MockFoodProvider(include_fixtures=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")

    # Dairy allergy blocks Paneer Tikka and _find_similar_safe_dish also blocks Jain paneer tikka
    disp_allergy = ToolDispatcher(
        provider, state, taste_profile=TasteProfile(diet="veg", allergies=("dairy",))
    )
    await disp_allergy.call("get_menu", {"restaurant_id": "rest_punjab"})
    await disp_allergy.call("add_to_cart", {"item_id": "pun_05", "quantity": 1})  # Chana masala (dairy-free)
    await disp_allergy.call("get_menu", {"restaurant_id": "rest-punjab"})
    res_allergy = await disp_allergy.call("add_to_cart", {"item_id": "paneer-tikka", "quantity": 1})
    assert "dairy" in res_allergy.lower()
    assert "Jain paneer tikka" not in res_allergy
    assert await disp_allergy._find_similar_safe_dish("Paneer Tikka", "rest_punjab") is None

    # Only 1 shared word ("paneer"): Chilli paneer must NOT match Paneer butter masala or Jain paneer tikka
    provider2 = MockFoodProvider(include_fixtures=True)
    disp_one_word = ToolDispatcher(provider2, CheckoutState(user_id="u2", session_id="s2"))
    await disp_one_word.call("get_menu", {"restaurant_id": "rest_punjab"})
    await disp_one_word.call("add_to_cart", {"item_id": "pun_01", "quantity": 1})
    await disp_one_word.call("get_menu", {"restaurant_id": "rest_wok"})
    res_one_word = await disp_one_word.call("add_to_cart", {"item_id": "wok_04", "quantity": 1})
    assert "no close safe match" in res_one_word.lower()


def test_wings_false_positive_fixed_in_guard() -> None:
    assert detect_diet_conflict_in_request("Give me paneer wings", "veg") is None
    conflict = detect_diet_conflict_in_request("Give me spicy chicken wings", "veg")
    assert conflict is not None
    assert "chicken" in conflict.lower()


@pytest.mark.asyncio
async def test_search_not_on_any_menu_returns_real_matching_dishes() -> None:
    provider = MockFoodProvider(include_fixtures=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state, taste_profile=TasteProfile(diet="veg"))

    out = await dispatcher.call("search_restaurants", {"query": "spicy paneer wings"})
    assert "not on any menu" in out.lower()
    assert "real matching dishes:" in out.lower()
    assert "paneer" in out.lower()
    assert "never invent dishes" in out.lower()


@pytest.mark.asyncio
async def test_tools_called_this_turn_logged_in_dev(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from types import SimpleNamespace

    from chat_handler import ChatSessionController
    from limits import AgentLimitsConfig, SessionLimitsController
    from session import Speak2EatAgent

    monkeypatch.setenv("APP_ENV", "development")
    get_agent_settings.cache_clear()

    class _Pub:
        async def publish_chat_reply(self, **_kw: Any) -> str:
            return "r1"

    class _Handle:
        def __init__(self) -> None:
            self.chat_items = [
                SimpleNamespace(type="function_call_output", role="tool", output="ok"),
                SimpleNamespace(role="assistant", text_content="Here you go.", content=["Here you go."]),
            ]

        async def wait_for_playout(self) -> None:
            return None

    class _Sess:
        def generate_reply(self, **_kw: Any) -> _Handle:
            return _Handle()

    provider = MockFoodProvider(include_fixtures=False)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    agent = Speak2EatAgent(instructions="test", provider=provider, checkout_state=state)
    limits = SessionLimitsController(AgentLimitsConfig.from_env(), user_id="user-1")
    controller = ChatSessionController(
        session=_Sess(),
        agent=agent,
        checkout_state=state,
        publisher=_Pub(),  # type: ignore[arg-type]
        limits=limits,
    )

    with caplog.at_level(logging.INFO, logger="speak2eat.chat"):
        await agent._dispatcher.call("search_restaurants", {"query": "dosa"})
        await controller.handle_chat(
            {"type": "chat", "session_id": "sess-1", "message_id": "m-log-1", "text": "Find dosa"}
        )

    assert any("TURN_TOOLS mode=chat" in rec.message for rec in caplog.records)
