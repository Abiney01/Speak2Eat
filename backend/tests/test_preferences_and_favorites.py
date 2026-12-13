"""Tests for structured preferences, favorites CRUD, taste-data wipe, and internal endpoints."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.db.account_repositories import get_order_repository
from app.db.repositories import MAX_FAVORITES_PER_LIST, get_user_repository
from app.main import app
from app.settings import settings

CSRF_HEADERS = {
    "X-Requested-With": "Speak2Eat",
    "Content-Type": "application/json",
}


async def _register_and_login(
    email: str, password: str = "StrongPass!123"
) -> tuple[TestClient, int]:
    client = TestClient(app, base_url="http://localhost")
    res = client.post(
        "/api/auth/register",
        json={"email": email, "password": password},
        headers=CSRF_HEADERS,
    )
    assert res.status_code == 200, res.text
    user = await get_user_repository().get_by_email(email)
    assert user is not None
    return client, user.id


@pytest.mark.asyncio
async def test_preferences_validation_rejects_bad_enums_and_oversized_fields() -> None:
    client, _ = await _register_and_login("pref-val@example.com")

    bad_payloads = [
        {"diet": "keto"},
        {"spice_level": "nuclear"},
        {"allergies": ["moon_dust"]},
        {"cuisines": ["martian"]},
        {"cuisines": ["south indian", "north indian", "hyderabadi", "chettinad", "mughlai", "chinese"]},
        {"dislikes": ["a" * 31]},
        {"dislikes": ["bad!chars"]},
        {"dislikes": [f"item{i}" for i in range(9)]},
        {"budget_min_paise": -1},
        {"budget_max_paise": 5_000_001},
        {"budget_min_paise": 50000, "budget_max_paise": 20000},
        {"unknown_field": "x"},
    ]
    for payload in bad_payloads:
        res = client.put("/api/preferences", json=payload, headers=CSRF_HEADERS)
        assert res.status_code == 422, f"Expected 422 for {payload}, got {res.status_code}"

    # Valid structured payload (including "non-veg" normalization)
    ok = client.put(
        "/api/preferences",
        json={
            "diet": "non-veg",
            "allergies": ["peanuts", "dairy"],
            "spice_level": "spicy",
            "cuisines": ["South Indian", "Hyderabadi"],
            "budget_min_paise": 20000,
            "budget_max_paise": 50000,
            "dislikes": ["mushrooms", "olives"],
        },
        headers=CSRF_HEADERS,
    )
    assert ok.status_code == 200, ok.text
    data = ok.json()
    assert data["diet"] == "non_veg"
    assert data["allergies"] == ["peanuts", "dairy"]
    assert data["spice_level"] == "spicy"
    assert data["cuisines"] == ["south indian", "hyderabadi"]
    assert data["budget_min_paise"] == 20000
    assert data["budget_max_paise"] == 50000
    assert data["dislikes"] == ["mushrooms", "olives"]


@pytest.mark.asyncio
async def test_favorites_crud_user_isolation_and_caps() -> None:
    client_a, _ = await _register_and_login("user-a@example.com")
    client_b, _ = await _register_and_login("user-b@example.com")

    # User A creates a favorite restaurant and dish
    r_res = client_a.post(
        "/api/favorites/restaurants",
        json={"provider": "swiggy", "restaurant_id": "rest-1", "name": "Dakshin"},
        headers=CSRF_HEADERS,
    )
    assert r_res.status_code == 201, r_res.text
    rest_id = r_res.json()["id"]

    # Duplicate restaurant returns 409
    dup_r = client_a.post(
        "/api/favorites/restaurants",
        json={"provider": "SWIGGY", "restaurant_id": "rest-1", "name": "Dakshin"},
        headers=CSRF_HEADERS,
    )
    assert dup_r.status_code == 409

    d_res = client_a.post(
        "/api/favorites/dishes",
        json={
            "provider": "SWIGGY",
            "restaurant_id": "rest-1",
            "item_id": "item-1",
            "name": "Masala Dosa",
            "price_paise": 14000,
        },
        headers=CSRF_HEADERS,
    )
    assert d_res.status_code == 201, d_res.text
    assert d_res.json()["order_count"] == 0
    dish_id = d_res.json()["id"]

    # User B cannot see, update, or delete User A's favorites
    assert client_b.get("/api/favorites/restaurants").json() == []
    assert client_b.get("/api/favorites/dishes").json() == []
    assert (
        client_b.patch(
            f"/api/favorites/restaurants/{rest_id}",
            json={"name": "Stolen"},
            headers=CSRF_HEADERS,
        ).status_code
        == 404
    )
    assert (
        client_b.delete(f"/api/favorites/restaurants/{rest_id}", headers=CSRF_HEADERS).status_code
        == 404
    )
    assert (
        client_b.delete(f"/api/favorites/dishes/{dish_id}", headers=CSRF_HEADERS).status_code
        == 404
    )

    # User A can update and delete their own
    upd = client_a.patch(
        f"/api/favorites/restaurants/{rest_id}",
        json={"name": "Dakshin Spice"},
        headers=CSRF_HEADERS,
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "Dakshin Spice"

    # Cap enforcement (50 max)
    for i in range(2, MAX_FAVORITES_PER_LIST + 1):
        res = client_a.post(
            "/api/favorites/restaurants",
            json={"provider": "SWIGGY", "restaurant_id": f"rest-{i}", "name": f"R{i}"},
            headers=CSRF_HEADERS,
        )
        assert res.status_code == 201
    over_cap = client_a.post(
        "/api/favorites/restaurants",
        json={"provider": "SWIGGY", "restaurant_id": "rest-over", "name": "Over"},
        headers=CSRF_HEADERS,
    )
    assert over_cap.status_code == 422


@pytest.mark.asyncio
async def test_order_derived_favorites_mood_stats_and_taste_wipe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "agent_internal_secret", SecretStr("test-agent-secret"))
    agent_headers = {"X-Agent-Secret": "test-agent-secret"}

    client, user_id = await _register_and_login("taste-wipe@example.com")
    client.put(
        "/api/preferences",
        json={"diet": "veg", "allergies": ["peanuts"], "dislikes": ["okra"]},
        headers=CSRF_HEADERS,
    )
    client.post(
        "/api/favorites/restaurants",
        json={"provider": "SWIGGY", "restaurant_id": "rest-9", "name": "Udupi"},
        headers=CSRF_HEADERS,
    )

    order_repo = get_order_repository()
    t1 = datetime.now(UTC) - timedelta(hours=2)
    t2 = datetime.now(UTC) - timedelta(hours=1)
    o1 = await order_repo.create_order(
        user_id,
        provider="SWIGGY",
        provider_order_ref="ref-1",
        idempotency_key="k1",
        status="PLACED",
        total_paise=15000,
        restaurant_id="rest-9",
        restaurant_name="Udupi",
        placed_at=t1,
        mood_tags=["comfort", "quick"],
        items=[("dosa-1", "Plain Dosa", 1, 15000)],
    )
    o2 = await order_repo.create_order(
        user_id,
        provider="SWIGGY",
        provider_order_ref="ref-2",
        idempotency_key="k2",
        status="SIMULATED",
        total_paise=16000,
        restaurant_id="rest-9",
        restaurant_name="Udupi",
        placed_at=t2,
        mood_tags=["comfort"],
        items=[("dosa-1", "Masala Dosa", 1, 16000)],
    )
    o_failed = await order_repo.create_order(
        user_id,
        provider="SWIGGY",
        provider_order_ref=None,
        idempotency_key="k3:failed",
        status="FAILED",
        total_paise=16000,
        restaurant_id="rest-9",
        restaurant_name="Udupi",
        items=[("dosa-1", "Masala Dosa", 1, 16000)],
    )

    # Unauthorized internal call rejected
    assert (
        client.post(
            "/api/internal/favorites/from-order",
            json={"user_id": user_id, "order_id": o1.id},
        ).status_code
        == 401
    )

    # Failed or unowned order rejected
    assert (
        client.post(
            "/api/internal/favorites/from-order",
            json={"user_id": user_id, "order_id": o_failed.id},
            headers=agent_headers,
        ).status_code
        == 404
    )

    # Derive from o1 and o2
    r1 = client.post(
        "/api/internal/favorites/from-order",
        json={"user_id": user_id, "order_id": o1.id},
        headers=agent_headers,
    )
    assert r1.status_code == 200
    assert r1.json()[0]["order_count"] == 1

    r2 = client.post(
        "/api/internal/favorites/from-order",
        json={"user_id": user_id, "order_id": o2.id},
        headers=agent_headers,
    )
    assert r2.status_code == 200
    assert r2.json()[0]["order_count"] == 2
    assert r2.json()[0]["name"] == "Masala Dosa"
    assert r2.json()[0]["price_paise"] == 16000

    # Compact taste profile includes preferences, favorites, and mood stats
    prof = client.get(f"/api/internal/taste-profile/{user_id}", headers=agent_headers)
    assert prof.status_code == 200
    pdata = prof.json()
    assert pdata["preferences"]["diet"] == "veg"
    assert len(pdata["favorite_restaurants"]) == 1
    assert len(pdata["favorite_dishes"]) == 1
    assert pdata["favorite_dishes"][0]["order_count"] == 2
    comfort_stats = [m for m in pdata["mood_dishes"] if m["mood_tag"] == "comfort"]
    assert len(comfort_stats) == 1
    assert comfort_stats[0]["order_count"] == 2

    # DELETE /api/me/taste-data wipes preferences, favorites, and mood tags, but keeps orders
    wipe = client.delete("/api/me/taste-data", headers=CSRF_HEADERS)
    assert wipe.status_code == 200
    assert client.get("/api/preferences").json()["diet"] is None
    assert client.get("/api/favorites/restaurants").json() == []
    assert client.get("/api/favorites/dishes").json() == []
    assert len(client.get("/api/orders").json()["items"]) == 3
    prof_after = client.get(f"/api/internal/taste-profile/{user_id}", headers=agent_headers)
    assert prof_after.json()["mood_dishes"] == []
