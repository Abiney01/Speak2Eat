"""Unit tests for rotating 3-card GET /api/me/header-insight backend."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.auth import (
    SESSION_COOKIE_NAME,
    _get_password_hasher,
    create_session_token,
)
from app.db.account_repositories import (
    InMemoryAddressRepository,
    InMemoryProviderConnectionRepository,
    set_address_repository,
    set_provider_connection_repository,
)
from app.db.repositories.favorites import (
    InMemoryFavoriteRepository,
    set_favorite_repository,
)
from app.db.repositories.orders import InMemoryOrderRepository, set_order_repository
from app.db.repositories.preferences import (
    InMemoryPreferenceRepository,
    PreferenceRecord,
    set_preference_repository,
)
from app.db.repositories.users import InMemoryUserRepository, set_user_repository
from app.main import app
from app.security.budget import daily_budget_store
from app.services.favorites import wipe_user_taste_data
from app.services.header_insight import (
    get_header_insight,
    get_ist_time_slot,
    header_insight_cache,
    invalidate_header_insight_cache,
    is_dish_safe_for_preferences,
    validate_llm_template_payload,
)
from app.services.menu_provider import MenuDish, StaticMenuProvider, set_menu_provider
from app.services.orders import create_internal_order
from app.services.preferences import upsert_user_preferences
from app.settings import settings


@pytest.fixture(autouse=True)
def _isolated_header_insight_state(monkeypatch: pytest.MonkeyPatch):
    order_repo = InMemoryOrderRepository()
    fav_repo = InMemoryFavoriteRepository()
    pref_repo = InMemoryPreferenceRepository()
    set_order_repository(order_repo)
    set_favorite_repository(fav_repo)
    set_preference_repository(pref_repo)
    header_insight_cache.reset()
    daily_budget_store.reset()
    # Never make real OpenAI API calls even if .env contains a key.
    monkeypatch.setattr(settings, "openai_api_key", SecretStr(""))
    set_menu_provider(StaticMenuProvider())
    yield order_repo, fav_repo, pref_repo
    header_insight_cache.reset()
    daily_budget_store.reset()


def test_ist_time_slots():
    assert get_ist_time_slot(datetime(2026, 12, 25, 23, 30, tzinfo=UTC)) == "morning"
    assert get_ist_time_slot(datetime(2026, 12, 26, 5, 29, tzinfo=UTC)) == "morning"
    assert get_ist_time_slot(datetime(2026, 12, 26, 5, 30, tzinfo=UTC)) == "afternoon"
    assert get_ist_time_slot(datetime(2026, 12, 26, 10, 30, tzinfo=UTC)) == "evening_snack"
    assert get_ist_time_slot(datetime(2026, 12, 26, 13, 30, tzinfo=UTC)) == "night"
    assert get_ist_time_slot(datetime(2026, 12, 25, 23, 29, tzinfo=UTC)) == "night"


def test_diet_allergy_dislike_and_unknown_metadata():
    unknown_dish = MenuDish(
        item_id="u1",
        name="Mystery Bowl",
        restaurant_id="r1",
        restaurant_name="Unknown Kitchen",
        diet=None,
        allergens=None,
    )
    veg_dairy_dish = MenuDish(
        item_id="v1",
        name="Paneer Butter Masala",
        restaurant_id="r1",
        restaurant_name="Spice Kitchen",
        diet="veg",
        vegan=False,
        jain=False,
        allergens=frozenset({"dairy"}),
    )

    assert is_dish_safe_for_preferences(unknown_dish, PreferenceRecord(user_id=1)) is True
    assert is_dish_safe_for_preferences(unknown_dish, PreferenceRecord(user_id=1, diet="veg")) is False
    assert (
        is_dish_safe_for_preferences(unknown_dish, PreferenceRecord(user_id=1, allergies=["peanuts"]))
        is False
    )
    assert (
        is_dish_safe_for_preferences(veg_dairy_dish, PreferenceRecord(user_id=1, allergies=["dairy"]))
        is False
    )
    assert (
        is_dish_safe_for_preferences(veg_dairy_dish, PreferenceRecord(user_id=1, dislikes=["paneer"]))
        is False
    )
    assert (
        is_dish_safe_for_preferences(veg_dairy_dish, PreferenceRecord(user_id=1, diet="vegan"))
        is False
    )


def test_llm_template_validator_rejects_digits_and_unknown_placeholders():
    allowed = {"dish", "count"}
    assert (
        validate_llm_template_payload(
            {"line1": "Ordered {dish} {count} times", "line2": "this month!", "highlight": "{dish}"},
            allowed,
        )
        is not None
    )
    assert (
        validate_llm_template_payload(
            {"line1": "Ordered {dish} 4 times", "line2": "this month!", "highlight": "{dish}"},
            allowed,
        )
        is None
    )
    assert (
        validate_llm_template_payload(
            {"line1": "Ordered {secret} {count} times", "line2": "this month!", "highlight": "{dish}"},
            allowed,
        )
        is None
    )


@pytest.mark.asyncio
async def test_no_history_returns_welcome_plus_two_safe_picks():
    res = await get_header_insight(1, now=datetime(2026, 12, 26, 13, 30, tzinfo=UTC))
    assert res.has_history is False
    assert res.source == "welcome"
    assert len(res.cards) == 3
    assert "first order" in res.cards[0].line1.lower()
    assert res.cards[1].kind == "recommendation"
    assert res.cards[2].kind == "recommendation"


@pytest.mark.asyncio
async def test_small_pool_fills_to_three_cards_with_extra_safe_recommendation(
    _isolated_header_insight_state,
):
    order_repo, _, _ = _isolated_header_insight_state
    await order_repo.create_order(
        1,
        provider="SWIGGY",
        provider_order_ref=None,
        idempotency_key="single-1",
        status="SIMULATED",
        total_paise=12000,
        restaurant_id="r1",
        restaurant_name="Dakshin Tiffin House",
        items=[("unknown_item", "Custom Dish", 1, 12000)],
        placed_at=datetime(2026, 12, 20, 12, 0, tzinfo=UTC),
    )
    res = await get_header_insight(1, now=datetime(2026, 12, 26, 13, 30, tzinfo=UTC))
    assert len(res.cards) == 3
    assert [c.kind for c in res.cards] == ["fact", "recommendation", "recommendation"]


@pytest.mark.asyncio
async def test_daily_fact_selection_persists_all_day_and_avoids_yesterday_next_day(
    _isolated_header_insight_state,
):
    order_repo, _, _ = _isolated_header_insight_state
    for i in range(2):
        await order_repo.create_order(
            1,
            provider="SWIGGY",
            provider_order_ref=None,
            idempotency_key=f"dec-{i}",
            status="SIMULATED",
            total_paise=12000,
            restaurant_id="rest_tiffin",
            restaurant_name="Dakshin Tiffin House",
            items=[("tif_03", "Masala dosa", 1, 12000)],
            placed_at=datetime(2026, 12, 10 + i, 12, 0, tzinfo=UTC),
            mood_tags=["comfort"],
        )

    day1_morning = datetime(2026, 12, 26, 2, 0, tzinfo=UTC)  # 07:30 IST
    day1_night = datetime(2026, 12, 26, 14, 0, tzinfo=UTC)  # 19:30 IST
    day2_morning = datetime(2026, 12, 27, 2, 0, tzinfo=UTC)  # 07:30 IST

    r1 = await get_header_insight(1, now=day1_morning)
    r2 = await get_header_insight(1, now=day1_night)
    day1_fact_texts = [(c.line1, c.line2) for c in r1.cards if c.kind == "fact"]
    day1_night_fact_texts = [(c.line1, c.line2) for c in r2.cards if c.kind == "fact"]
    assert day1_fact_texts == day1_night_fact_texts
    assert r1.time_slot == "morning"
    assert r2.time_slot == "night"

    r3 = await get_header_insight(1, now=day2_morning)
    day2_fact_texts = [(c.line1, c.line2) for c in r3.cards if c.kind == "fact"]
    assert day2_fact_texts != day1_fact_texts


@pytest.mark.asyncio
async def test_month_rollover_january_vs_december(_isolated_header_insight_state):
    order_repo, _, _ = _isolated_header_insight_state
    # 1 order in Dec 2026, 2 orders in Jan 2027 -> up 1 order compared to last month
    await order_repo.create_order(
        1,
        provider="SWIGGY",
        provider_order_ref=None,
        idempotency_key="dec-old",
        status="SIMULATED",
        total_paise=12000,
        restaurant_id="r1",
        restaurant_name="Kitchen A",
        items=[("x1", "Plain rice", 1, 12000)],
        placed_at=datetime(2026, 12, 20, 12, 0, tzinfo=UTC),
    )
    for i in range(2):
        await order_repo.create_order(
            1,
            provider="SWIGGY",
            provider_order_ref=None,
            idempotency_key=f"jan-{i}",
            status="SIMULATED",
            total_paise=12000,
            restaurant_id="r1",
            restaurant_name="Kitchen A",
            items=[("x2", "Dal", 1, 12000)],
            placed_at=datetime(2027, 1, 5 + i, 12, 0, tzinfo=UTC),
        )

    # First day picks monthly_dish_count + favorite_restaurant
    await get_header_insight(1, now=datetime(2027, 1, 10, 13, 30, tzinfo=UTC))
    # Next day rotates to month_over_month fact
    res = await get_header_insight(1, now=datetime(2027, 1, 11, 13, 30, tzinfo=UTC))
    all_lines = " ".join(f"{c.line1} {c.line2}" for c in res.cards)
    assert "up 1 order" in all_lines.lower()


@pytest.mark.asyncio
async def test_single_llm_call_per_build_no_names_and_timeout_fallback(
    monkeypatch: pytest.MonkeyPatch, _isolated_header_insight_state
):
    order_repo, _, _ = _isolated_header_insight_state
    await order_repo.create_order(
        7,
        provider="SWIGGY",
        provider_order_ref=None,
        idempotency_key="k1",
        status="SIMULATED",
        total_paise=20000,
        restaurant_id="r1",
        restaurant_name="Secret Restaurant Name",
        items=[("d1", "Secret Dish Name", 1, 20000)],
        placed_at=datetime(2026, 12, 20, 12, 0, tzinfo=UTC),
    )

    monkeypatch.setattr(settings, "openai_api_key", SecretStr("sk-test-fake"))
    captured_bodies: list[str] = []

    class FakeResponse:
        status_code = 200

        def json(self):
            payload = json.loads(captured_bodies[-1])
            user_content = json.loads(payload["messages"][1]["content"])
            return {
                "usage": {"total_tokens": 55},
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "cards": [
                                        {
                                            "id": c["id"],
                                            "line1": "Loving " + "{" + c["allowed_placeholders"][0] + "}",
                                            "line2": "enjoy it today!",
                                            "highlight": "{" + c["allowed_placeholders"][0] + "}",
                                        }
                                        for c in user_content["cards"]
                                    ]
                                }
                            )
                        }
                    }
                ],
            }

    async def fake_post(self, url, **kwargs):
        captured_bodies.append(json.dumps(kwargs.get("json", {})))
        return FakeResponse()

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        res = await get_header_insight(7, now=datetime(2026, 12, 26, 13, 30, tzinfo=UTC))

    assert len(captured_bodies) == 1  # exactly ONE LLM call per response build
    assert res.source == "llm"
    assert daily_budget_store.get_usage("7") >= 55
    assert "Secret Restaurant Name" not in captured_bodies[0]
    assert "Secret Dish Name" not in captured_bodies[0]

    # Timeout fallback caches template and does not retry on next load
    invalidate_header_insight_cache(7)
    timeout_mock = AsyncMock(side_effect=httpx.ReadTimeout("timeout"))
    with patch.object(httpx.AsyncClient, "post", new=timeout_mock):
        res_fb = await get_header_insight(7, now=datetime(2026, 12, 26, 13, 30, tzinfo=UTC))
        res_cached = await get_header_insight(7, now=datetime(2026, 12, 26, 13, 30, tzinfo=UTC))

    assert res_fb.source == "template"
    assert res_cached.source == "template"
    assert timeout_mock.call_count == 1


@pytest.mark.asyncio
async def test_skips_llm_when_daily_budget_reached(
    monkeypatch: pytest.MonkeyPatch, _isolated_header_insight_state
):
    order_repo, _, _ = _isolated_header_insight_state
    await order_repo.create_order(
        9,
        provider="SWIGGY",
        provider_order_ref=None,
        idempotency_key="budget-order-1",
        status="SIMULATED",
        total_paise=15000,
        restaurant_id="r1",
        restaurant_name="Home Bowl Kitchen",
        items=[("d1", "Dal khichdi", 1, 15000)],
        placed_at=datetime(2026, 12, 20, 12, 0, tzinfo=UTC),
    )
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("sk-test-fake"))
    monkeypatch.setattr(settings, "max_user_daily_tokens", 10)
    daily_budget_store.add_tokens("9", 10)

    post_mock = AsyncMock()
    with patch.object(httpx.AsyncClient, "post", new=post_mock):
        res = await get_header_insight(9, now=datetime(2026, 12, 26, 13, 30, tzinfo=UTC))

    assert res.source == "template"
    assert post_mock.call_count == 0


@pytest.mark.asyncio
async def test_cache_invalidation_on_order_pref_wipe_and_delete(
    _isolated_header_insight_state,
):
    now = datetime(2026, 12, 26, 13, 30, tzinfo=UTC)
    date_key = "2026-12-26"
    slot = "night"

    initial = await get_header_insight(1, now=now)
    assert initial.has_history is False
    assert header_insight_cache.get(1, date_key, slot) is not None

    await create_internal_order(
        1,
        provider="SWIGGY",
        provider_order_ref=None,
        idempotency_key="ord-1",
        status="SIMULATED",
        total_paise=15000,
        restaurant_id="r1",
        restaurant_name="Deccan Spice",
        items=[("d1", "Masala dosa", 1, 15000)],
        placed_at=now,
    )
    assert header_insight_cache.get(1, date_key, slot) is None

    await get_header_insight(1, now=now)
    assert header_insight_cache.get(1, date_key, slot) is not None
    await upsert_user_preferences(1, diet="veg")
    assert header_insight_cache.get(1, date_key, slot) is None

    await get_header_insight(1, now=now)
    assert header_insight_cache.get(1, date_key, slot) is not None
    await wipe_user_taste_data(1)
    assert header_insight_cache.get(1, date_key, slot) is None

    user_repo = InMemoryUserRepository()
    set_user_repository(user_repo)
    set_address_repository(InMemoryAddressRepository())
    set_provider_connection_repository(InMemoryProviderConnectionRepository())
    pw_hash = _get_password_hasher().hash("test-password-123")
    created_user = await user_repo.create_user(email="del@example.com", password_hash=pw_hash)
    await get_header_insight(created_user.id, now=now)
    assert header_insight_cache.get(created_user.id, date_key, slot) is not None

    token = create_session_token(
        user_id=str(created_user.id),
        numeric_user_id=created_user.id,
        session_id="sess-del",
        session_version=created_user.session_version,
    )
    client = TestClient(app, base_url="http://localhost")
    client.cookies.set(SESSION_COOKIE_NAME, token)
    resp = client.request(
        "DELETE",
        "/api/auth/me",
        json={"password": "test-password-123"},
        headers={
            "X-Requested-With": "Speak2Eat",
            "Content-Type": "application/json",
            "Origin": "http://localhost:5173",
        },
    )
    assert resp.status_code == 200
    assert header_insight_cache.get(created_user.id, date_key, slot) is None
