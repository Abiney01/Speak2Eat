"""Regression tests for dish-scoped menu price verification, chat/voice parity, and mode/ctx fixes."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest
from chat_handler import ChatSessionController
from gate import CheckoutState
from guard import verify_spoken_reply
from limits import AgentLimitsConfig, SessionLimitsController
from publishing import RoomDataPublisher
from session import Speak2EatAgent
from tools import MockFoodProvider

TURN_3_REPLY = """Here are some dishes from Karaikudi Kitchen:

1. Curd rice - 110 INR
2. Vegetable kurma with parotta - 170 INR
3. Egg curry - 160 INR

Let me know if you’d like to order any of these!"""

TURN_4_REPLY = """Here are some dishes from Karaikudi Kitchen:

1. Curd Rice - 110 INR
2. Egg Curry - 160 INR
3. Vegetable Kurma with Parotta - 170 INR
4. Chicken Chettinad - 290 INR
5. Chicken 65 Biryani - 280 INR
6. Mutton Pepper Fry - 360 INR
7. Spiced Buttermilk - 40 INR
8. Nannari Sherbet - 50 INR

Would you like to order something from this menu?"""


class _FakeLocalParticipant:
    def __init__(self) -> None:
        self.published: list[tuple[bytes, str, list[str] | None]] = []

    async def publish_data(
        self,
        payload: bytes,
        *,
        reliable: bool = True,
        destination_identities: list[str] | None = None,
        topic: str = "",
    ) -> None:
        self.published.append((payload, topic, destination_identities))


class _FakeRoom:
    def __init__(self) -> None:
        self.name = "test-room"
        self.local_participant = _FakeLocalParticipant()


class _FakeHandle:
    def __init__(self, chat_items: list[object]) -> None:
        self.chat_items = chat_items

    async def wait_for_playout(self) -> None:
        return None


class _FakeSession:
    def __init__(self, turns: list[list[object]]) -> None:
        self._turns = list(turns)
        self.output = SimpleNamespace(
            set_audio_enabled=lambda _v: None,
            set_transcription_enabled=lambda _v: None,
        )
        self.input = SimpleNamespace(set_audio_enabled=lambda _v: None)

    def generate_reply(self, **_kwargs: object) -> _FakeHandle:
        return _FakeHandle(self._turns.pop(0))

    def interrupt(self) -> None:
        return None


def _make_agent() -> Speak2EatAgent:
    provider = MockFoodProvider()
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    return Speak2EatAgent(instructions="test", provider=provider, checkout_state=state)


@pytest.mark.asyncio
async def test_turn3_and_turn4_log_replies_pass_chat_and_voice() -> None:
    agent = _make_agent()
    # Populate dispatcher dish prices with the real Karaikudi get_menu call.
    await agent._call_tool("get_menu", {"restaurant_id": "rest_chettinad", "query": None})

    # Turn 3 reply passes (empty cart)
    assert agent.verify_reply(TURN_3_REPLY) == TURN_3_REPLY
    # Turn 4 follow-up with no tool call passes in chat (allowed_prices empty)
    assert agent.verify_reply(TURN_4_REPLY, allowed_prices=frozenset()) == TURN_4_REPLY
    # Voice mode (tts_node calls verify_reply with no allowed_prices) passes
    assert agent.verify_reply(TURN_4_REPLY) == TURN_4_REPLY


@pytest.mark.asyncio
async def test_chat_followup_turn_no_tool_passes_and_restores_mode() -> None:
    room = _FakeRoom()
    agent = _make_agent()
    await agent._call_tool("get_menu", {"restaurant_id": "rest_chettinad", "query": None})
    agent.set_active_mode("voice")

    msg = SimpleNamespace(role="assistant", text_content=TURN_4_REPLY, content=[TURN_4_REPLY])
    session = _FakeSession([[msg]])
    limits = SessionLimitsController(
        AgentLimitsConfig.from_env(),
        user_id="user-1",
        session_id="sess-1",
        room=room.name,
    )
    publisher = RoomDataPublisher(room, target_identity="user-1")
    controller = ChatSessionController(
        session=session,
        agent=agent,
        checkout_state=agent._checkout_state,
        publisher=publisher,
        limits=limits,
    )
    controller.mode = "voice"

    status = await controller.handle_chat(
        {"type": "chat", "session_id": "sess-1", "message_id": "m1", "text": "show me the menu"}
    )
    assert status == "replied"
    assert room.local_participant.published
    raw_payload = room.local_participant.published[-1][0]
    payload = raw_payload.decode("utf-8") if isinstance(raw_payload, bytes) else raw_payload
    assert "Curd Rice - 110 INR" in payload
    assert "Nannari Sherbet - 50 INR" in payload
    # Previous mode ("voice") restored after chat turn finishes
    assert agent._active_mode == "voice"


@pytest.mark.asyncio
async def test_swapped_invented_wrong_total_and_false_cart_claim_replaced(
    caplog: pytest.LogCaptureFixture,
) -> None:
    agent = _make_agent()
    await agent._call_tool("get_menu", {"restaurant_id": "rest_chettinad", "query": None})
    expected = "Your cart has no items, total rupees 0."

    bad_replies = [
        ("Curd rice - 160 INR", "dish_price_mismatch"),
        ("Curd rice - 999 INR", "dish_price_mismatch"),
        ("Your total is Rs 999.", "unmatched_price"),
        ("I added Curd rice to your cart.", "cart_claim_empty_cart"),
    ]
    for bad, expected_reason in bad_replies:
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="speak2eat.guard"):
            res = agent.verify_reply(bad)
        assert res == expected
        assert f"reason={expected_reason}" in caplog.text
        assert bad not in caplog.text


def test_dish_price_checked_before_cart_total_shortcut() -> None:
    cart_160 = {
        "items": [{"name": "Egg curry", "quantity": 1, "price_paise": 16000}],
        "total_paise": 16000,
    }
    dish_prices = {"curd rice": 110.0, "egg curry": 160.0}
    # Even though cart total is 160, stating Curd rice costs 160 must be replaced.
    res = verify_spoken_reply(
        "Curd rice - 160 INR",
        cart_160,
        allowed_dish_prices=dish_prices,
    )
    assert res == "Your cart has 1 Egg curry, total rupees 160."
    # Legitimate cart total statement with no dish name still passes.
    assert (
        verify_spoken_reply(
            "Your total is Rs 160.",
            cart_160,
            allowed_dish_prices=dish_prices,
        )
        == "Your total is Rs 160."
    )


def test_restaurant_scoped_dish_prices_and_latest_wins() -> None:
    empty_cart = {"items": [], "total_paise": 0}
    by_rest = {
        "rest_a": {"curd rice": 110.0},
        "rest_b": {"curd rice": 150.0},
    }
    names = {"rest_a": "Karaikudi Kitchen", "rest_b": "Udupi Darbar"}

    # Correct scoped prices pass
    assert (
        verify_spoken_reply(
            "At Karaikudi Kitchen: Curd rice - 110 INR",
            empty_cart,
            allowed_dish_prices_by_restaurant=by_rest,
            restaurant_names=names,
            active_restaurant_id="rest_b",
        )
        == "At Karaikudi Kitchen: Curd rice - 110 INR"
    )
    assert (
        verify_spoken_reply(
            "At Udupi Darbar: Curd rice - 150 INR",
            empty_cart,
            allowed_dish_prices_by_restaurant=by_rest,
            restaurant_names=names,
            active_restaurant_id="rest_a",
        )
        == "At Udupi Darbar: Curd rice - 150 INR"
    )
    # Wrong price for named restaurant is rejected even though another restaurant charges 150
    assert (
        verify_spoken_reply(
            "At Karaikudi Kitchen: Curd rice - 150 INR",
            empty_cart,
            allowed_dish_prices_by_restaurant=by_rest,
            restaurant_names=names,
            active_restaurant_id="rest_b",
        )
        == "Your cart has no items, total rupees 0."
    )


def test_suffix_rupee_symbol_matches_at_end_of_line() -> None:
    empty_cart = {"items": [], "total_paise": 0}
    dish_prices = {"curd rice": 110.0}
    # Correct suffix ₹ at end of line passes
    assert (
        verify_spoken_reply("Curd rice - 110₹", empty_cart, allowed_dish_prices=dish_prices)
        == "Curd rice - 110₹"
    )
    # Wrong suffix ₹ at end of line is caught and replaced
    assert (
        verify_spoken_reply("Curd rice - 999₹", empty_cart, allowed_dish_prices=dish_prices)
        == "Your cart has no items, total rupees 0."
    )
    # Suffix ₹ before newline list item does not match across newline
    multi = "1. Curd rice - 110₹\n2. Egg curry - 160₹"
    assert (
        verify_spoken_reply(
            multi,
            empty_cart,
            allowed_dish_prices={"curd rice": 110.0, "egg curry": 160.0},
        )
        == multi
    )


def test_budget_filter_phrase_passes_but_total_and_cart_claims_stay_blocked() -> None:
    empty_cart = {"items": [], "total_paise": 0}
    reply = (
        "Here are some tasty options under 300 rupees: \n\n"
        "From Punjab Grill, you can have the Chicken Dum Biryani for 290. "
        "At Karaikudi Kitchen, there's Chicken Chettinad also for 290 or Egg Curry for 160."
    )
    assert verify_spoken_reply(reply, empty_cart) == reply
    # "total ... under 300 rupees" must still be rejected
    assert (
        verify_spoken_reply("Your total is under 300 rupees.", empty_cart)
        == "Your cart has no items, total rupees 0."
    )
    # Cart claim with filter word must still be rejected
    assert (
        verify_spoken_reply("Your cart has items under 300 rupees.", empty_cart)
        == "Your cart has no items, total rupees 0."
    )
