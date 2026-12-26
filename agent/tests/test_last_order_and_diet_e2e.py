"""Tests for get_last_order, repeat last order, two-turn follow-up, and E2E diet/allergy matrix."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from chat_handler import ChatSessionController, _extract_tool_prices
from gate import CheckoutState
from limits import AgentLimitsConfig, SessionLimitsController
from publishing import RoomDataPublisher
from recommender import TasteProfile, filter_menu_items, recommend_dishes
from session import Speak2EatAgent
from tools import MockFoodProvider, ToolDispatcher


class _FakeLocalParticipant:
    def __init__(self) -> None:
        self.published: list[dict[str, Any]] = []

    async def publish_data(
        self,
        payload: bytes | str,
        *,
        reliable: bool = True,
        destination_identities: list[str] | None = None,
        topic: str = "",
    ) -> None:
        self.published.append(
            {
                "payload": json.loads(payload if isinstance(payload, str) else payload.decode()),
                "reliable": reliable,
                "destination_identities": destination_identities or [],
                "topic": topic,
            }
        )


class _FakeRoom:
    def __init__(self) -> None:
        self.name = "room-last-1"
        self.local_participant = _FakeLocalParticipant()


class _FakeIO:
    def set_audio_enabled(self, enabled: bool) -> None:
        pass

    def set_transcription_enabled(self, enabled: bool) -> None:
        pass


class _FakeHandle:
    def __init__(self, chat_items: list[Any]) -> None:
        self.chat_items = chat_items

    async def wait_for_playout(self) -> None:
        return None


class _FakeTurnSession:
    def __init__(self, turns: list[list[Any]]) -> None:
        self.input = _FakeIO()
        self.output = _FakeIO()
        self._turns = list(turns)
        self._idx = 0

    def generate_reply(self, *, user_input: str, input_modality: str = "text") -> _FakeHandle:
        items = self._turns[self._idx]
        self._idx += 1
        return _FakeHandle(items)

    def interrupt(self) -> None:
        pass


@pytest.mark.asyncio
async def test_last_order_differs_from_most_frequent_usual() -> None:
    """Latest order (Amritsar Courtyard) must be returned, not the more frequent Sagar Ratna usual."""
    provider = MockFoodProvider(fixtures_only=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")

    latest_order = {
        "orderId": 99,
        "provider": "SWIGGY",
        "status": "SIMULATED",
        "restaurantId": "rest_punjab",
        "restaurantName": "Amritsar Courtyard",
        "totalPaise": 25000,
        "placedAt": "2026-12-25T15:00:00+00:00",
        "items": [{"itemId": "pun_04", "name": "Jain paneer tikka", "quantity": 1}],
    }
    usual_order = {
        "provider": "SWIGGY",
        "restaurantId": "rest_tiffin",
        "restaurantName": "Dakshin Tiffin House",
        "items": [{"itemId": "tif_01", "name": "Idli with coconut chutney", "quantity": 2}],
        "timesOrdered": 5,
        "lastOrderedAt": "2026-12-20T10:00:00+00:00",
        "confidence": "repeated",
    }

    async def _get_last() -> dict[str, Any]:
        return {"order": latest_order}

    async def _get_usual(_rest: str | None) -> dict[str, Any]:
        return usual_order

    dispatcher = ToolDispatcher(
        provider,
        state,
        on_get_last_order=_get_last,
        on_get_usual=_get_usual,
    )
    last_out = await dispatcher.call("get_last_order", {"repeat": False})
    usual_out = await dispatcher.call("get_usual_order", {})

    assert "Amritsar Courtyard" in last_out
    assert "Jain paneer tikka" in last_out
    assert "total_rupees=250" in last_out
    assert "Dakshin Tiffin House" in usual_out
    assert "Idli with coconut chutney" in usual_out


@pytest.mark.asyncio
async def test_last_order_includes_same_session_placed_order() -> None:
    provider = MockFoodProvider(fixtures_only=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")

    older_backend = {
        "orderId": 10,
        "provider": "SWIGGY",
        "status": "PLACED",
        "restaurantId": "rest_tiffin",
        "restaurantName": "Dakshin Tiffin House",
        "totalPaise": 7000,
        "placedAt": "2026-12-20T10:00:00+00:00",
        "items": [{"itemId": "tif_01", "name": "Idli with coconut chutney", "quantity": 1}],
    }

    async def _get_last() -> dict[str, Any]:
        return {"order": older_backend}

    dispatcher = ToolDispatcher(provider, state, on_get_last_order=_get_last)
    dispatcher.record_order_context(
        {
            "provider": "SWIGGY",
            "restaurant_id": "rest_wok",
            "restaurant_name": "Red Lantern Wok",
            "items": [{"id": "wok_02", "name": "Veg hakka noodles", "quantity": 2, "price_paise": 18000}],
            "total_paise": 39000,
        },
        total_paise=39000,
        placed_at="2026-12-25T16:30:00+00:00",
        status="SIMULATED",
    )

    out = await dispatcher.call("get_last_order", {"repeat": False})
    assert "Red Lantern Wok" in out
    assert "Veg hakka noodles" in out
    assert "x2" in out
    assert "total_rupees=390" in out


@pytest.mark.asyncio
async def test_last_order_empty_and_failure_never_substitute() -> None:
    provider = MockFoodProvider(fixtures_only=True)
    state = CheckoutState(user_id="user-1", session_id="sess-1")

    async def _empty() -> dict[str, Any]:
        return {"order": None}

    async def _failed() -> None:
        return None

    async def _only_failed_status() -> dict[str, Any]:
        return {
            "order": {
                "orderId": 1,
                "status": "FAILED",
                "restaurantId": "rest_tiffin",
                "restaurantName": "Dakshin Tiffin House",
                "totalPaise": 7000,
                "placedAt": "2026-12-25T16:00:00+00:00",
                "items": [{"itemId": "tif_01", "name": "Idli", "quantity": 1}],
            }
        }

    d_empty = ToolDispatcher(provider, state, on_get_last_order=_empty)
    assert await d_empty.call("get_last_order", {}) == "No previous order found."

    d_fail = ToolDispatcher(provider, state, on_get_last_order=_failed)
    assert await d_fail.call("get_last_order", {}) == "I can't check your last order right now."

    d_bad_status = ToolDispatcher(provider, state, on_get_last_order=_only_failed_status)
    assert await d_bad_status.call("get_last_order", {}) == "No previous order found."


@pytest.mark.asyncio
async def test_last_order_two_turn_followup_price_check_allows_tool_total() -> None:
    """Turn 1: 'what was my last order?' -> Turn 2: 'how much was it?' calls get_last_order again."""
    room = _FakeRoom()
    provider = MockFoodProvider(fixtures_only=True)
    await provider.add_to_cart("tif_01", 1)  # cart total is Rs 100 (70 + 30 fee)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    publisher = RoomDataPublisher(room, target_identity="user-1")
    agent = Speak2EatAgent(instructions="test", provider=provider, checkout_state=state)
    agent.set_fetched_cart(await provider.get_cart())

    tool_out = SimpleNamespace(
        type="function_call_output",
        role="tool",
        output="Last order from Amritsar Courtyard (2026-12-25, restaurant_id=rest_punjab, status=SIMULATED): Jain paneer tikka x1. total_rupees=250.",
    )
    assert 250.0 in _extract_tool_prices([tool_out])

    turn1 = [
        tool_out,
        SimpleNamespace(role="assistant", text_content="Your last order was Jain paneer tikka from Amritsar Courtyard.", content=["Your last order was Jain paneer tikka from Amritsar Courtyard."]),
    ]
    turn2 = [
        tool_out,
        SimpleNamespace(role="assistant", text_content="It was Rs 250.", content=["It was Rs 250."]),
    ]
    session = _FakeTurnSession([turn1, turn2])
    limits = SessionLimitsController(AgentLimitsConfig.from_env(), user_id="user-1", session_id="sess-1", room=room.name)
    controller = ChatSessionController(
        session=session,
        agent=agent,
        checkout_state=state,
        publisher=publisher,
        limits=limits,
    )

    assert await controller.handle_chat({"type": "chat", "session_id": "sess-1", "message_id": "t1", "text": "What was my last order?"}) == "replied"
    assert await controller.handle_chat({"type": "chat", "session_id": "sess-1", "message_id": "t2", "text": "How much was it?"}) == "replied"
    reply2 = room.local_participant.published[-1]["payload"]["text"]
    assert "250" in reply2


@pytest.mark.asyncio
async def test_repeat_last_order_rechecks_diet_allergy_availability_and_other_restaurant_cart() -> None:
    provider = MockFoodProvider(fixtures_only=True)
    # Put an item from Dakshin Tiffin in the cart first
    await provider.add_to_cart("tif_01", 1)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    profile = TasteProfile(diet="veg", allergies=("dairy",))

    last_order = {
        "orderId": 42,
        "provider": "SWIGGY",
        "status": "SIMULATED",
        "restaurantId": "rest_chettinad",
        "restaurantName": "Karaikudi Kitchen",
        "totalPaise": 59000,
        "placedAt": "2026-12-25T14:00:00+00:00",
        "items": [
            {"itemId": "che_09", "name": "Nannari sherbet", "quantity": 2},       # allowed (veg, no dairy, avail)
            {"itemId": "che_01", "name": "Curd rice", "quantity": 1},             # blocked (dairy allergy)
            {"itemId": "che_04", "name": "Chicken Chettinad", "quantity": 1},     # blocked (veg diet)
            {"itemId": "che_07", "name": "Nethili fish fry", "quantity": 1},      # blocked (unavailable)
        ],
    }

    async def _get_last() -> dict[str, Any]:
        return {"order": last_order}

    dispatcher = ToolDispatcher(provider, state, taste_profile=profile, on_get_last_order=_get_last)
    out = await dispatcher.call("get_last_order", {"repeat": True})

    assert "Allowed:" in out and "Nannari sherbet" in out and "x2" in out and "id=che_09" in out
    assert "Blocked:" in out
    assert "Curd rice" in out and "dairy" in out.lower()
    assert "Chicken Chettinad" in out and "veg" in out.lower()
    assert "Nethili fish fry" in out and "unavailable" in out.lower()
    assert "Dakshin Tiffin House" in out and "never clear it silently" in out.lower()
    # Cart must remain untouched (not cleared or modified)
    cart = await provider.get_cart()
    assert [i["id"] for i in cart["items"]] == ["tif_01"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("diet", "blocked_id", "allowed_id"),
    [
        ("veg", "che_04", "che_01"),
        ("vegan", "tif_02", "tif_01"),
        ("jain", "tif_03", "tif_01"),
        ("eggetarian", "che_04", "che_02"),
        ("non_veg", "che_07", "che_04"),  # che_07 unavailable
    ],
)
async def test_diet_matrix_recommendations_and_add_to_cart(
    diet: str,
    blocked_id: str,
    allowed_id: str,
) -> None:
    provider = MockFoodProvider(fixtures_only=True)
    restaurants = await provider.search_restaurants("", None)
    all_items: list[dict[str, Any]] = []
    for r in restaurants:
        all_items.extend(await provider.get_menu(r["id"]))

    profile = TasteProfile(diet=diet)
    eligible_ids = {i["id"] for i in filter_menu_items(all_items, profile)}
    assert allowed_id in eligible_ids
    assert blocked_id not in eligible_ids

    recs = recommend_dishes(all_items, profile, limit=2)
    assert all(r.item_id != blocked_id for r in recs)

    blocked_item = next(i for i in all_items if i["id"] == blocked_id)
    dispatcher = ToolDispatcher(provider, CheckoutState(user_id="u1", session_id="s1"), taste_profile=profile)
    await dispatcher.call("get_menu", {"restaurant_id": blocked_item["restaurant_id"]})
    out = await dispatcher.call("add_to_cart", {"item_id": blocked_id, "quantity": 1})
    assert "cannot add" in out.lower()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "allergy",
    [
        "peanuts",
        "tree_nuts",
        "dairy",
        "eggs",
        "gluten",
        "soy",
        "fish",
        "shellfish",
        "sesame",
        "mustard",
        "sulfites",
    ],
)
async def test_every_allergy_filters_and_blocks_matching_items(allergy: str) -> None:
    provider = MockFoodProvider(fixtures_only=True)
    restaurants = await provider.search_restaurants("", None)
    all_items: list[dict[str, Any]] = []
    for r in restaurants:
        all_items.extend(await provider.get_menu(r["id"]))

    profile = TasteProfile(allergies=(allergy,))
    eligible = filter_menu_items(all_items, profile)
    for item in eligible:
        assert allergy not in (item.get("allergens") or [])


@pytest.mark.asyncio
async def test_mid_session_preference_change_invalidates_checkout_and_blocks_new_adds() -> None:
    provider = MockFoodProvider(fixtures_only=True)
    state = CheckoutState(user_id="u1", session_id="s1")
    dispatcher = ToolDispatcher(provider, state, taste_profile=TasteProfile(diet="non_veg"))

    await dispatcher.call("get_menu", {"restaurant_id": "rest_chettinad"})
    await dispatcher.call("add_to_cart", {"item_id": "che_04", "quantity": 1})  # Chicken Chettinad
    await dispatcher.call("request_checkout", {})
    assert state.active_token is not None

    # Change diet to veg mid-session
    out = await dispatcher.call(
        "set_preference",
        {"field": "diet", "value": "veg", "action": "add", "confirmed": True},
    )
    assert "review" in out.lower()
    assert state.active_token is None
    assert state.last_heard_summary_hash is None

    # Adding another non-veg dish is now blocked
    add_out = await dispatcher.call("add_to_cart", {"item_id": "che_05", "quantity": 1})
    assert "cannot add" in add_out.lower()
    assert "veg" in add_out.lower()


@pytest.mark.asyncio
async def test_replay_last_order_past_orders_recommendations_then_add_to_cart() -> None:
    """Replay: get_last_order(repeat=True) Sagar Ratna -> get_past_orders Dakshin Tiffin -> get_recommendations -> add_to_cart tif_02."""
    provider = MockFoodProvider(include_fixtures=True)
    state = CheckoutState(user_id="user-3", session_id="sess-replay")

    sagar_last = {
        "orderId": 10,
        "provider": "SWIGGY",
        "status": "SIMULATED",
        "restaurantId": "rest-sagar",
        "restaurantName": "Sagar Ratna",
        "totalPaise": 12000,
        "placedAt": "2026-12-25T10:00:00+00:00",
        "items": [{"itemId": "idli-sambar", "name": "Idli Sambar", "quantity": 1}],
    }
    dakshin_past = [
        {
            "orderId": 19,
            "provider": "SWIGGY",
            "status": "SIMULATED",
            "restaurantId": "rest_tiffin",
            "restaurantName": "Dakshin Tiffin House",
            "placedAt": "2026-12-25T16:18:00+00:00",
            "items": [
                {"itemId": "tif_02", "name": "Ghee pongal", "quantity": 1},
                {"itemId": "tif_old", "name": "Legacy Special", "quantity": 1},
            ],
        }
    ]

    async def _get_last() -> dict[str, Any]:
        return {"order": sagar_last}

    async def _get_past(_rest_id: str | None) -> list[dict[str, Any]]:
        return dakshin_past

    dispatcher = ToolDispatcher(
        provider,
        state,
        on_get_last_order=_get_last,
        on_get_past_orders=_get_past,
    )

    # 1. get_last_order(repeat=True) loads Sagar Ratna
    last_out = await dispatcher.call("get_last_order", {"repeat": True})
    assert "Sagar Ratna" in last_out

    # 2. get_past_orders matches tif_02 on Dakshin Tiffin menu and flags unmatched dish
    past_out = await dispatcher.call("get_past_orders", {"restaurant_name": "Dakshin Tiffin House"})
    assert "id=tif_02" in past_out
    assert "restaurant_id=rest_tiffin" in past_out
    assert "could not match on current menu" in past_out

    # 3. get_recommendations fetches Amritsar Courtyard and records its items
    rec_out = await dispatcher.call("get_recommendations", {"restaurant_id": "rest_punjab"})
    assert "rest_punjab" in rec_out

    # 4. add_to_cart tif_02 succeeds despite Sagar Ratna being the last get_last_order restaurant
    add_out = await dispatcher.call("add_to_cart", {"item_id": "tif_02", "quantity": 1})
    assert "Ghee pongal" in add_out
    cart = await provider.get_cart()
    assert cart["restaurant_id"] == "rest_tiffin"
    assert [i["id"] for i in cart["items"]] == ["tif_02"]

    # 5. Adding an item from another restaurant asks first and never clears the cart silently
    cross_out = await dispatcher.call("add_to_cart", {"item_id": "idli-sambar", "quantity": 1})
    assert "never clear it silently" in cross_out.lower()
    cart_after = await provider.get_cart()
    assert [i["id"] for i in cart_after["items"]] == ["tif_02"]

    # 6. Unknown bogus item returns lookup error, not "unavailable"
    dispatcher.reset_turn()
    miss_out = await dispatcher.call("add_to_cart", {"item_id": "nonexistent_999", "quantity": 1})
    assert "lookup error" in miss_out.lower()
    assert "not an unavailable item" in miss_out.lower()


@pytest.mark.asyncio
async def test_replay_cross_restaurant_add_still_blocks_allergy() -> None:
    """Cross-restaurant add_to_cart must still recheck allergies on the item's own live menu."""
    provider = MockFoodProvider(include_fixtures=True)
    state = CheckoutState(user_id="user-3", session_id="sess-allergy")

    async def _get_past(_rest_id: str | None) -> list[dict[str, Any]]:
        return [
            {
                "orderId": 19,
                "restaurantId": "rest_tiffin",
                "restaurantName": "Dakshin Tiffin House",
                "placedAt": "2026-12-25T16:18:00+00:00",
                "items": [{"itemId": "tif_02", "name": "Ghee pongal", "quantity": 1}],
            }
        ]

    dispatcher = ToolDispatcher(
        provider,
        state,
        taste_profile=TasteProfile(allergies=("dairy",)),
        on_get_past_orders=_get_past,
    )
    await dispatcher.call("get_menu", {"restaurant_id": "rest-sagar"})
    await dispatcher.call("get_past_orders", {"restaurant_name": "Dakshin Tiffin House"})
    out = await dispatcher.call("add_to_cart", {"item_id": "tif_02", "quantity": 1})
    assert "cannot add" in out.lower()
    assert "dairy" in out.lower()
    assert (await provider.get_cart())["items"] == []
