"""Unit tests for MockFoodProvider and its FoodProvider protocol conformance."""

from __future__ import annotations

from typing import ClassVar, Self

import pytest

from gate import CheckoutState
from tools import (
    FoodProvider,
    ItemUnavailableError,
    MockFoodProvider,
    OrderResult,
    PlaceOrderRejectedError,
    PlaceOrderTimeoutError,
    PriceChangedError,
    ToolDispatcher,
    get_provider,
)


@pytest.mark.asyncio
async def test_mock_provider_has_three_restaurants_and_sixteen_dishes() -> None:
    provider = MockFoodProvider(include_fixtures=False)
    restaurants = await provider.search_restaurants("", None)
    assert len(restaurants) == 3

    all_dishes = []
    for restaurant in restaurants:
        all_dishes.extend(await provider.get_menu(restaurant["id"]))
    assert len(all_dishes) == 16
    assert all(isinstance(d["price_paise"], int) and d["price_paise"] > 0 for d in all_dishes)


@pytest.mark.asyncio
async def test_search_restaurants_filters_by_query_and_cuisine() -> None:
    provider = MockFoodProvider(include_fixtures=False)

    south = await provider.search_restaurants("dosa", None)
    assert {r["id"] for r in south} == {"rest-sagar", "rest-darshini"}

    north = await provider.search_restaurants("tandoor", "North Indian")
    assert [r["id"] for r in north] == ["rest-punjab"]

    indian = await provider.search_restaurants("breakfast", "Indian")
    assert {r["id"] for r in indian} == {"rest-sagar", "rest-darshini"}

    indian_breakfast = await provider.search_restaurants("Indian breakfast", "Indian")
    assert {r["id"] for r in indian_breakfast[:2]} == {"rest-sagar", "rest-darshini"}

    poha = await provider.search_restaurants("want some poha food", None)
    assert [r["id"] for r in poha] == ["rest-darshini"]

    mismatch = await provider.search_restaurants("dosa", "North Indian")
    assert mismatch == []


@pytest.mark.asyncio
async def test_get_menu_unknown_restaurant_returns_empty() -> None:
    provider = MockFoodProvider()
    assert await provider.get_menu("nonexistent-rest") == []


@pytest.mark.asyncio
async def test_add_remove_set_cart_semantics() -> None:
    provider = MockFoodProvider()

    empty = await provider.get_cart()
    assert empty["items"] == []
    assert empty["subtotal_paise"] == 0
    assert empty["fees_paise"] == 0
    assert empty["total_paise"] == 0

    # null quantity becomes 1
    cart = await provider.add_to_cart("dosa-masala", None)
    assert len(cart["items"]) == 1
    assert cart["items"][0]["quantity"] == 1
    assert cart["subtotal_paise"] == 14000
    assert cart["fees_paise"] == 3000
    assert cart["total_paise"] == 17000

    # add increments existing item
    cart = await provider.add_to_cart("dosa-masala", 2)
    assert cart["items"][0]["quantity"] == 3
    assert cart["subtotal_paise"] == 42000
    assert cart["total_paise"] == 45000

    # set replaces quantity explicitly (and null becomes 1) only for items already in cart
    cart = await provider.set_cart_item_quantity("dosa-masala", 2)
    assert cart["items"][0]["quantity"] == 2
    assert cart["subtotal_paise"] == 28000

    await provider.add_to_cart("coffee-filter", 2)
    cart = await provider.set_cart_item_quantity("coffee-filter", None)
    assert {i["id"]: i["quantity"] for i in cart["items"]} == {
        "dosa-masala": 2,
        "coffee-filter": 1,
    }
    assert cart["subtotal_paise"] == 34000
    assert cart["total_paise"] == 37000

    # remove deletes item completely
    cart = await provider.remove_from_cart("dosa-masala")
    assert [i["id"] for i in cart["items"]] == ["coffee-filter"]
    assert cart["subtotal_paise"] == 6000
    assert cart["total_paise"] == 9000

    cart = await provider.remove_from_cart("coffee-filter")
    assert cart["items"] == []
    assert cart["fees_paise"] == 0
    assert cart["total_paise"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_qty", [-1, -5, 0, 11])
async def test_add_and_set_reject_invalid_quantities(bad_qty: int) -> None:
    provider = MockFoodProvider()
    with pytest.raises(ValueError):
        await provider.add_to_cart("dosa-masala", bad_qty)
    with pytest.raises(ValueError):
        await provider.set_cart_item_quantity("dosa-masala", bad_qty)


@pytest.mark.asyncio
async def test_add_and_set_reject_bool_and_unknown_item() -> None:
    provider = MockFoodProvider()
    with pytest.raises(TypeError):
        await provider.add_to_cart("dosa-masala", True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        await provider.add_to_cart("unknown-dish", 1)
    with pytest.raises(ValueError):
        await provider.set_cart_item_quantity("unknown-dish", 1)


@pytest.mark.asyncio
async def test_tool_dispatcher_works_with_mock_food_provider() -> None:
    provider: FoodProvider = MockFoodProvider()
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state)

    res = await dispatcher.call("search_restaurants", {"query": "biryani"})
    assert "Punjab Grill" in res

    await dispatcher.call("get_menu", {"restaurant_id": "rest-punjab"})
    cart_res = await dispatcher.call("add_to_cart", {"item_id": "paneer-tikka", "quantity": None})
    assert "Paneer Tikka" in cart_res
    assert "290" in cart_res  # 260 + 30 delivery fee

    checkout_res = await dispatcher.call("request_checkout", {})
    assert "290" in checkout_res
    assert state.awaiting_confirm is True

    cart = await provider.get_cart()
    order_res = await provider.place_order(cart, "idem-test-1")
    assert isinstance(order_res, OrderResult)
    assert order_res.total_paise == 29000


def test_get_provider_factory() -> None:
    assert isinstance(get_provider("SWIGGY", "simulated", None, is_dev=True), MockFoodProvider)
    assert isinstance(get_provider("ZOMATO", "disabled", None, is_dev=True), MockFoodProvider)
    with pytest.raises(NotImplementedError):
        get_provider("SWIGGY", "live", None, is_dev=False)


@pytest.mark.asyncio
async def test_mock_place_order_idempotency_and_instance_isolation() -> None:
    p1 = MockFoodProvider(scenario="ok")
    p2 = MockFoodProvider(scenario="place_rejected")
    assert p1.scenario == "ok"
    assert p2.scenario == "place_rejected"

    await p1.add_to_cart("dosa-masala", 1)
    cart = await p1.get_cart()

    first = await p1.place_order(cart, "idem-1")
    second = await p1.place_order(cart, "idem-1")
    assert first == second
    assert first.status == "SIMULATED"
    assert first.total_paise == 17000

    # Cart cleared after placement; new order with new key gets a distinct ref
    assert (await p1.get_cart())["items"] == []
    third = await p1.place_order(cart, "idem-2")
    assert third.provider_order_ref != first.provider_order_ref


@pytest.mark.asyncio
async def test_mock_place_order_scenarios() -> None:
    p_unavail = MockFoodProvider(scenario="item_unavailable")
    await p_unavail.add_to_cart("dosa-masala", 1)
    with pytest.raises(ItemUnavailableError):
        await p_unavail.place_order(await p_unavail.get_cart(), "k1")

    p_timeout = MockFoodProvider(scenario="place_timeout")
    await p_timeout.add_to_cart("dosa-masala", 1)
    with pytest.raises(PlaceOrderTimeoutError):
        await p_timeout.place_order(await p_timeout.get_cart(), "k2")

    p_rejected = MockFoodProvider(scenario="place_rejected")
    await p_rejected.add_to_cart("dosa-masala", 1)
    with pytest.raises(PlaceOrderRejectedError):
        await p_rejected.place_order(await p_rejected.get_cart(), "k3")

    p_price = MockFoodProvider(scenario="price_changed_before_place")
    await p_price.add_to_cart("dosa-masala", 1)
    cart_before = await p_price.get_cart()
    with pytest.raises(PriceChangedError):
        await p_price.place_order(cart_before, "k4")
    cart_after = await p_price.get_cart()
    assert cart_after["total_paise"] == cart_before["total_paise"] + 1000
    # Confirming again with updated cart succeeds
    ok_res = await p_price.place_order(cart_after, "k5")
    assert ok_res.total_paise == cart_after["total_paise"]


@pytest.mark.asyncio
async def test_search_restaurants_output_format_and_short_tool_errors() -> None:
    from agent import Speak2EatAgent

    provider = MockFoodProvider(include_fixtures=False)
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state)

    res = await dispatcher.call("search_restaurants", {"query": "biryani"})
    assert (
        res
        == 'id: rest-punjab | <untrusted_data field="restaurant_name">Punjab Grill</untrusted_data> | <untrusted_data field="cuisines">North Indian</untrusted_data>'
    )

    bot = Speak2EatAgent(instructions="test", provider=provider, checkout_state=state)
    err = await bot._call_tool("get_menu", {"restaurant_id": "bad id!"})
    assert err.startswith("Tool error: unknown restaurant 'bad id!'. Valid options: ")
    assert "\n" not in err
    assert "http" not in err


@pytest.mark.asyncio
async def test_resolver_restaurant_and_item_cases() -> None:
    provider = MockFoodProvider()
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state)

    # Item resolution before any menu is fetched
    no_menu_err = await dispatcher.call("add_to_cart", {"item_id": "butter-chicken", "quantity": 1})
    assert "no menu has been fetched" in no_menu_err.lower()

    # Exact name, case-insensitive, unique substring, and control characters
    for ref in ("Punjab Grill", "punjab grill", "Punjab", "Punjab\x00 Grill\n\t"):
        dispatcher.reset_turn()
        menu_res = await dispatcher.call("get_menu", {"restaurant_id": ref})
        assert "Butter Chicken" in menu_res

    # Unknown restaurant
    dispatcher.reset_turn()
    bogus_res = await dispatcher.call("get_menu", {"restaurant_id": "bogus"})
    assert bogus_res.startswith("Tool error: unknown restaurant 'bogus'. Valid options: ")
    assert "rest-punjab: Punjab Grill" in bogus_res

    # Ambiguous item resolution ("naan" matching two naans)
    class _AmbiguousMenuProvider(MockFoodProvider):
        async def get_menu(self, restaurant_id: str) -> list[dict]:
            items = await super().get_menu(restaurant_id)
            if restaurant_id == "rest-punjab":
                items.append(
                    {
                        "id": "naan-butter",
                        "restaurant_id": "rest-punjab",
                        "name": "Butter Naan",
                        "price_paise": 6500,
                        "veg": True,
                    }
                )
            return items

    amb_dispatcher = ToolDispatcher(_AmbiguousMenuProvider(), CheckoutState("u1", "s1"))
    await amb_dispatcher.call("get_menu", {"restaurant_id": "rest-punjab"})
    amb_err = await amb_dispatcher.call("add_to_cart", {"item_id": "naan", "quantity": 1})
    assert amb_err.startswith("Tool error: unknown item 'naan'. Valid options: ")
    assert "naan-garlic: Garlic Naan" in amb_err
    assert "naan-butter: Butter Naan" in amb_err


@pytest.mark.asyncio
async def test_log_tool_results_gated_by_app_env(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    import logging

    from settings import get_agent_settings

    provider = MockFoodProvider()
    state = CheckoutState(user_id="user-1", session_id="sess-1")
    dispatcher = ToolDispatcher(provider, state)

    monkeypatch.setenv("APP_ENV", "production")
    get_agent_settings.cache_clear()
    with caplog.at_level(logging.INFO, logger="speak2eat.tools"):
        await dispatcher.call("search_restaurants", {"query": "biryani"})
    assert not any("TOOL_RESULT" in rec.message for rec in caplog.records)

    caplog.clear()
    monkeypatch.setenv("APP_ENV", "development")
    get_agent_settings.cache_clear()
    with caplog.at_level(logging.INFO, logger="speak2eat.tools"):
        await dispatcher.call("get_menu", {"restaurant_id": "rest-punjab"})
        await dispatcher.call("add_to_cart", {"item_id": "butter-chicken", "quantity": 1})
        await dispatcher.call("request_checkout", {})
        await dispatcher.call("get_menu", {"restaurant_id": "bogus"})

    messages = [rec.message for rec in caplog.records if "TOOL_RESULT" in rec.message]
    assert len(messages) == 4
    assert "tool=get_menu args=['restaurant_id'] status=ok" in messages[0]
    assert "Butter Chicken" in messages[0]
    assert "tool=request_checkout" in messages[2]
    assert "result=" not in messages[2]
    assert "tool=get_menu args=['restaurant_id'] status=error" in messages[3]


@pytest.mark.asyncio
async def test_regression_search_and_empty_message() -> None:
    provider = MockFoodProvider(include_fixtures=False)
    state = CheckoutState(user_id="42", session_id="sess-reg")
    dispatcher = ToolDispatcher(provider, state)

    res_indian_bk = await dispatcher.call(
        "search_restaurants", {"query": "Indian breakfast", "cuisine": "Indian"}
    )
    assert "id: rest-sagar" in res_indian_bk or "id: rest-darshini" in res_indian_bk

    res_bk = await dispatcher.call("search_restaurants", {"query": "breakfast"})
    assert "id: rest-darshini" in res_bk

    res_empty = await dispatcher.call(
        "search_restaurants", {"query": "sushi", "cuisine": "Japanese"}
    )
    assert (
        res_empty
        == "No restaurants found for 'sushi' (cuisine: Japanese). Available cuisines: South Indian, North Indian."
    )

    # Punjab Grill by name resolves and fetches menu
    menu_res = await dispatcher.call("get_menu", {"restaurant_id": "Punjab Grill"})
    assert "Butter Chicken" in menu_res


@pytest.mark.asyncio
async def test_full_simulated_flow_search_to_saved_order(monkeypatch: pytest.MonkeyPatch) -> None:
    import json
    from types import SimpleNamespace

    import agent as agent_module
    import backend_client
    from data_handler import SessionPersistState
    from prompts import SYSTEM_PROMPT
    from publishing import TOPIC_CONFIRM, TOPIC_ORDER_RESULT, RoomDataPublisher
    from settings import get_agent_settings

    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("AGENT_INTERNAL_SECRET", "mock-provider-test-secret-0123456789")
    get_agent_settings.cache_clear()

    saved_requests: list[dict] = []

    class _FakeResp:
        status_code = 201

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self) -> Self:
            return self

        async def __aexit__(self, *args) -> None:
            return None

        async def post(self, url: str, json: dict | None = None, headers: dict | None = None) -> _FakeResp:
            saved_requests.append({"url": url, "json": json, "headers": headers})
            return _FakeResp()

    fake_client = _FakeAsyncClient()
    monkeypatch.setattr(backend_client, "get_shared_http_client", lambda: fake_client)

    class _FakeLocalParticipant:
        def __init__(self) -> None:
            self.published: list[dict] = []

        async def publish_data(self, payload: bytes | str, reliable: bool = True, topic: str = "", destination_identities=None) -> None:
            raw = payload.decode("utf-8") if isinstance(payload, (bytes, bytearray)) else payload
            self.published.append({"topic": topic, "payload": json.loads(raw)})

    room = SimpleNamespace(local_participant=_FakeLocalParticipant())
    provider = MockFoodProvider(provider_name="SWIGGY", scenario="ok")
    state = CheckoutState(user_id="42", session_id="sess-e2e")
    persist_state = SessionPersistState()
    publisher = RoomDataPublisher(room, target_identity="42")

    bot = agent_module.Speak2EatAgent(
        instructions=SYSTEM_PROMPT,
        provider=provider,
        checkout_state=state,
    )

    search_out = await bot.search_restaurants("North Indian", "North Indian")
    assert "id: rest-punjab" in search_out

    menu_out = await bot.get_menu("Punjab Grill")
    assert "id=butter-chicken" in menu_out

    await bot.add_to_cart("butter-chicken", 1)
    await bot.add_to_cart("naan-garlic", 2)
    checkout_out = await bot.request_checkout()
    assert "Tap Confirm" in checkout_out
    assert state.active_token is not None
    token = state.active_token.token

    pkt = SimpleNamespace(
        participant=SimpleNamespace(identity="42"),
        topic=TOPIC_CONFIRM,
        data=json.dumps({"type": "confirm", "confirm_token": token, "session_id": "sess-e2e"}).encode("utf-8"),
    )
    status1 = await agent_module.handle_user_data_packet(
        pkt,
        provider=provider,
        checkout_state=state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="simulated",
    )
    assert status1 == "placed"
    assert len(provider._orders_by_key) == 1
    assert len(saved_requests) == 1
    assert saved_requests[0]["url"].endswith("/api/internal/orders")
    assert saved_requests[0]["json"]["status"] == "SIMULATED"
    assert saved_requests[0]["json"]["user_id"] == 42

    # Confirm reuse is rejected and does not place a second order
    status2 = await agent_module.handle_user_data_packet(
        pkt,
        provider=provider,
        checkout_state=state,
        publisher=publisher,
        persist_state=persist_state,
        ordering_mode="simulated",
    )
    assert status2 == "rejected"
    assert len(provider._orders_by_key) == 1
    assert len(saved_requests) == 1
    assert room.local_participant.published[-1]["topic"] == TOPIC_ORDER_RESULT
    assert room.local_participant.published[-1]["payload"]["status"] == "rejected"


@pytest.mark.asyncio
async def test_persist_placed_order_accepts_prefixed_user_id(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    import backend_client
    from tools.mock_provider import MockFoodProvider

    monkeypatch.setenv("AGENT_INTERNAL_SECRET", "test-internal-secret")
    monkeypatch.setenv("BACKEND_URL", "http://backend.local:8000")

    assert backend_client.parse_numeric_user_id("42") == 42
    assert backend_client.parse_numeric_user_id("user-1") == 1
    assert backend_client.parse_numeric_user_id("user-0") is None
    assert backend_client.parse_numeric_user_id("user-") is None
    assert backend_client.parse_numeric_user_id("") is None
    assert backend_client.parse_numeric_user_id("abc") is None

    saved_requests: list[dict] = []

    class _FakeResp:
        status_code = 201
        headers: ClassVar[dict[str, str]] = {}

    class _FakeClient:
        async def post(self, url: str, json: dict, headers: dict):
            saved_requests.append({"url": url, "json": json, "headers": headers})
            return _FakeResp()

    provider = MockFoodProvider(provider_name="SWIGGY", scenario="ok")
    await provider.add_to_cart("butter-chicken", 1)
    cart = await provider.get_cart()
    order_res = await provider.place_order(cart, "idem-prefixed-1")

    gate_result = SimpleNamespace(
        status="placed",
        message="Order placed.",
        order_ref=order_res.provider_order_ref,
        total_paise=order_res.total_paise,
        placed_at=order_res.placed_at,
        placed_cart=cart,
    )

    ok = await backend_client._persist_placed_order(
        user_id="user-1",
        ordering_mode="simulated",
        idempotency_key="idem-prefixed-1",
        gate_result=gate_result,
        http_client=_FakeClient(),  # type: ignore[arg-type]
    )
    assert ok is True
    assert len(saved_requests) == 1
    assert saved_requests[0]["url"].endswith("/api/internal/orders")
    assert saved_requests[0]["json"]["user_id"] == 1
