"""Replay and regression tests for cart safety, quantity path, checkout recheck, and voice reply grounding."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from data_handler import SessionPersistState, handle_user_data_packet
from gate import CheckoutState, place_order
from guard import verify_spoken_reply
from publishing import (
    TOPIC_CONFIRM,
    TOPIC_REMOVE_ITEM,
    TOPIC_REQUEST_CHECKOUT,
    RoomDataPublisher,
)
from recommender import TasteProfile
from session import Speak2EatAgent
from tools.dispatcher import ToolDispatcher
from tools.mock_provider import MockFoodProvider


class _FakeLocalParticipant:
    def __init__(self) -> None:
        self.published: list[tuple[str, dict]] = []

    async def publish_data(self, payload, *, reliable: bool, destination_identities, topic: str) -> None:
        self.published.append((topic, json.loads(payload)))


class _FakeRoom:
    def __init__(self) -> None:
        self.local_participant = _FakeLocalParticipant()

    def isconnected(self) -> bool:
        return True


def _packet(topic: str, payload: dict, identity: str = "user-1") -> object:
    return SimpleNamespace(
        topic=topic,
        data=json.dumps(payload).encode("utf-8"),
        participant=SimpleNamespace(identity=identity),
    )


@pytest.mark.asyncio
async def test_replay_veg_user_che04_blocked_on_add_and_set_quantity() -> None:
    """Replay: veg user has add_to_cart(che_04) blocked twice, then set_cart_item_quantity(che_04, 2) blocked."""
    provider = MockFoodProvider()
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(
        provider,
        state,
        taste_profile=TasteProfile(diet="veg"),
        profile_loaded=True,
    )

    menu_out = await dispatcher.call("get_menu", {"restaurant_id": "rest_chettinad"})
    assert "che_04" in menu_out

    first_add = await dispatcher.call("add_to_cart", {"item_id": "che_04", "quantity": 1})
    second_add = await dispatcher.call("add_to_cart", {"item_id": "che_04", "quantity": 1})
    assert "Cannot add" in first_add
    assert "veg" in first_add.lower()
    assert "Cannot add" in second_add

    qty_out = await dispatcher.call("set_cart_item_quantity", {"item_id": "che_04", "quantity": 2})
    assert "not in your cart" in qty_out.lower()

    cart = await provider.get_cart()
    assert cart["items"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("allergy", "item_id"),
    [
        ("dairy", "che_03"),  # Vegetable kurma with parotta (allergens: dairy, gluten, tree_nut)
        ("peanuts", "tif_01"),  # We'll override/check dynamically via peanut dish below if needed
    ],
)
async def test_allergy_blocked_on_set_cart_item_quantity_increase(allergy: str, item_id: str) -> None:
    """Increasing quantity of a conflicting allergen item in the cart is blocked."""
    provider = MockFoodProvider()
    state = CheckoutState(user_id="user-1", session_id="sess-1")

    # Find an actual item on mock menus containing the allergen
    target_rest_id = ""
    target_item_id = ""
    for rest in await provider.search_restaurants("", None):
        rid = rest["id"]
        for item in await provider.get_menu(rid):
            allergens = [a.lower() for a in (item.get("allergens") or [])]
            if allergy in allergens or allergy.rstrip("s") in allergens:
                if item.get("available") is not False:
                    target_rest_id = rid
                    target_item_id = item["id"]
                    break
        if target_item_id:
            break
    assert target_item_id, f"Expected a mock menu item with allergen {allergy}"

    # Start with no allergies so item can enter cart legitimately
    dispatcher = ToolDispatcher(
        provider,
        state,
        taste_profile=TasteProfile(),
        profile_loaded=True,
    )
    await dispatcher.call("get_menu", {"restaurant_id": target_rest_id})
    await dispatcher.call("add_to_cart", {"item_id": target_item_id, "quantity": 1})

    # Also verify set_cart_item_quantity cannot insert it when absent after allergy is set
    # First increase while ALREADY in cart with the new allergy
    dispatcher.set_taste_profile(TasteProfile(allergies=(allergy,)))
    inc_out = await dispatcher.call(
        "set_cart_item_quantity", {"item_id": target_item_id, "quantity": 2}
    )
    assert "Cannot add" in inc_out
    assert "allerg" in inc_out.lower()
    cart = await provider.get_cart()
    assert cart["items"][0]["quantity"] == 1

    # Remove it, then try set_cart_item_quantity when NOT in cart
    await dispatcher.call("remove_from_cart", {"item_id": target_item_id})
    add_via_qty = await dispatcher.call(
        "set_cart_item_quantity", {"item_id": target_item_id, "quantity": 2}
    )
    assert "not in your cart" in add_via_qty.lower()
    assert (await provider.get_cart())["items"] == []


@pytest.mark.asyncio
async def test_lowering_quantity_and_removing_always_work_even_when_conflicting_or_profile_unloaded() -> None:
    """User can always lower quantity or remove a conflicting/unavailable item, even if profile_loaded=False."""
    provider = MockFoodProvider()
    await provider.add_to_cart("che_04", 3)  # Chicken Chettinad x3 directly in provider

    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(
        provider,
        state,
        taste_profile=TasteProfile(diet="veg"),
        profile_loaded=False,
    )

    # Lowering works even with veg diet + profile_loaded=False
    lowered = await dispatcher.call("set_cart_item_quantity", {"item_id": "che_04", "quantity": 1})
    assert "x1" in lowered
    assert (await provider.get_cart())["items"][0]["quantity"] == 1

    # Increasing still fails closed
    blocked = await dispatcher.call("set_cart_item_quantity", {"item_id": "che_04", "quantity": 2})
    assert "Cannot add or increase" in blocked
    assert (await provider.get_cart())["items"][0]["quantity"] == 1

    # Removing works even with veg diet + profile_loaded=False
    removed = await dispatcher.call("remove_from_cart", {"item_id": "che_04"})
    assert "empty" in removed.lower()
    assert (await provider.get_cart())["items"] == []


@pytest.mark.asyncio
async def test_checkout_and_confirm_refuse_conflict_in_checkout_only_mode_and_allow_remove() -> None:
    """In checkout_only mode, request_checkout and confirm refuse conflicting cart items and expose remove."""
    provider = MockFoodProvider()
    await provider.add_to_cart("che_03", 1)  # veg
    await provider.add_to_cart("che_04", 2)  # non_veg conflict

    room = _FakeRoom()
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    publisher = RoomDataPublisher(room, "user-1")
    agent = Speak2EatAgent(
        instructions="test",
        provider=provider,
        checkout_state=state,
        taste_profile=TasteProfile(diet="veg"),
        profile_loaded=True,
    )
    persist_state = SessionPersistState(checkout_only=True)

    # 1. ToolDispatcher.request_checkout refuses
    tool_res = await agent._dispatcher.call("request_checkout", {})
    assert "Chicken Chettinad" in tool_res
    assert "veg" in tool_res.lower()
    assert state.active_token is None

    # 2. TOPIC_REQUEST_CHECKOUT in checkout_only mode refuses and publishes conflicts
    res_co = await handle_user_data_packet(
        _packet(TOPIC_REQUEST_CHECKOUT, {"type": "request_checkout"}),
        provider=provider,
        checkout_state=state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="simulated",
        agent=agent,
    )
    assert res_co == "rejected"
    order_results = [p for t, p in room.local_participant.published if t == "s2e.order_result"]
    assert order_results
    assert order_results[-1]["conflicts"] == [
        {
            "item_id": "che_04",
            "name": "Chicken Chettinad",
            "reason": "conflicts with your veg diet",
        }
    ]

    # 3. Even if a confirm token had been issued earlier, TOPIC_CONFIRM refuses it
    stale_token = state.issue_confirm_token(await provider.get_cart())
    res_confirm = await handle_user_data_packet(
        _packet(
            TOPIC_CONFIRM,
            {"type": "confirm", "confirm_token": stale_token, "session_id": "sess-1"},
        ),
        provider=provider,
        checkout_state=state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="simulated",
        agent=agent,
    )
    assert res_confirm == "rejected"
    assert state.active_token is None
    assert len((await provider.get_cart())["items"]) == 2

    # 4. Direct gate.place_order also refuses when profile is passed
    fresh_token = state.issue_confirm_token(await provider.get_cart())
    gate_res = await place_order(
        state,
        confirm_token=fresh_token,
        sender_identity="user-1",
        idempotency_key="idem-conflict-1",
        provider=provider,
        ordering_mode="simulated",
        session_id="sess-1",
        taste_profile=TasteProfile(diet="veg"),
        profile_loaded=True,
    )
    assert gate_res.status == "rejected"
    assert gate_res.conflicts and gate_res.conflicts[0]["item_id"] == "che_04"

    # 5. TOPIC_REMOVE_ITEM works in checkout_only mode
    res_rm = await handle_user_data_packet(
        _packet(TOPIC_REMOVE_ITEM, {"type": "remove_item", "item_id": "che_04"}),
        provider=provider,
        checkout_state=state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="simulated",
        agent=agent,
    )
    assert res_rm == "item_removed"
    remaining = (await provider.get_cart())["items"]
    assert [i["id"] for i in remaining] == ["che_03"]

    # 6. Now checkout succeeds with the safe item
    res_co_ok = await handle_user_data_packet(
        _packet(TOPIC_REQUEST_CHECKOUT, {"type": "request_checkout"}),
        provider=provider,
        checkout_state=state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="simulated",
        agent=agent,
    )
    assert res_co_ok == "checkout_requested"
    assert state.active_token is not None


@pytest.mark.asyncio
async def test_add_one_more_parotta_resolves_cart_item_or_asks_when_ambiguous() -> None:
    """'Add one more parotta' resolves uniquely to the matching cart item, or asks when ambiguous."""
    provider = MockFoodProvider()
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(
        provider,
        state,
        taste_profile=TasteProfile(diet="veg"),
        profile_loaded=True,
    )
    await dispatcher.call("get_menu", {"restaurant_id": "rest_chettinad"})
    await dispatcher.call("add_to_cart", {"item_id": "che_03", "quantity": 1})  # Vegetable kurma with parotta

    # Unique match in cart
    out = await dispatcher.call("add_to_cart", {"item_id": "parotta", "quantity": 1})
    assert "x2" in out
    cart = await provider.get_cart()
    assert cart["items"][0]["id"] == "che_03"
    assert cart["items"][0]["quantity"] == 2

    # Inject a second item containing 'parotta' to test ambiguity
    original_get_cart = provider.get_cart

    async def _ambiguous_cart():
        c = await original_get_cart()
        c["items"] = [
            *c["items"],
            {"id": "par_99", "name": "Malabar parotta", "quantity": 1, "price_paise": 6000},
        ]
        return c

    provider.get_cart = _ambiguous_cart  # type: ignore[method-assign]
    ambig = await dispatcher.call("add_to_cart", {"item_id": "parotta", "quantity": 1})
    assert "multiple items in your cart match" in ambig.lower()
    assert "ask the user" in ambig.lower()


def test_verify_spoken_reply_catches_wrong_item_and_wrong_quantity() -> None:
    """Wrong item name/quantity claims are replaced with deterministic cart summary."""
    cart = {
        "items": [
            {"id": "che_03", "name": "Vegetable kurma with parotta", "quantity": 1, "price_paise": 17000},
            {"id": "che_04", "name": "Chicken Chettinad", "quantity": 2, "price_paise": 29000},
        ],
        "subtotal_paise": 75000,
        "fees_paise": 4000,
        "total_paise": 79000,
    }

    # Agent misnamed che_04 as Vegetable kurma x2
    reply_wrong_qty = verify_spoken_reply("I set Vegetable kurma to 2.", cart)
    assert "Chicken Chettinad" in reply_wrong_qty
    assert "2 Chicken Chettinad" in reply_wrong_qty

    # Full cart summary omitting Chicken Chettinad
    reply_omitted = verify_spoken_reply("Your cart has Vegetable kurma with parotta.", cart)
    assert "Chicken Chettinad" in reply_omitted


@pytest.mark.asyncio
async def test_voice_tts_node_runs_verify_reply_before_speaking() -> None:
    """Voice path (Speak2EatAgent.tts_node) replaces unverified text before TTS synthesis."""
    provider = MockFoodProvider()
    await provider.add_to_cart("che_04", 2)
    cart = await provider.get_cart()
    agent = Speak2EatAgent(
        instructions="test",
        provider=provider,
        cart=cart,
        taste_profile=TasteProfile(diet="veg"),
        profile_loaded=True,
    )

    spoken_inputs: list[str] = []

    async def _fake_default_tts(_self, text_stream, _model_settings):
        spoken_inputs.append("".join([chunk async for chunk in text_stream]))
        if False:
            yield None

    async def _bad_llm_stream():
        yield "I set Vegetable kurma to 2."

    with patch("session.Agent.default.tts_node", new=_fake_default_tts):
        async for _ in agent.tts_node(_bad_llm_stream(), None):  # type: ignore[arg-type]
            pass

    assert len(spoken_inputs) == 1
    assert "Chicken Chettinad" in spoken_inputs[0]
    assert "2 Chicken Chettinad" in spoken_inputs[0]
    assert "Vegetable kurma" not in spoken_inputs[0]
