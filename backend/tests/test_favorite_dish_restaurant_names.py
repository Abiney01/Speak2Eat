"""Tests for restaurant_name propagation on favorite dishes in internal agent endpoints."""

from datetime import UTC, datetime, timedelta

import pytest
from app.db.account_repositories import get_favorite_repository, get_order_repository
from app.db.repositories import get_user_repository
from app.main import app
from app.settings import settings
from fastapi.testclient import TestClient
from pydantic import SecretStr

CSRF_HEADERS = {
    "X-Requested-With": "Speak2Eat",
    "Content-Type": "application/json",
}


async def _register_and_login(email: str) -> tuple[TestClient, int]:
    client = TestClient(app, base_url="http://localhost")
    res = client.post(
        "/api/auth/register",
        json={"email": email, "password": "StrongPass!123"},
        headers=CSRF_HEADERS,
    )
    assert res.status_code == 200, res.text
    user = await get_user_repository().get_by_email(email)
    assert user is not None
    return client, user.id


@pytest.mark.asyncio
async def test_internal_endpoints_include_restaurant_name_and_handle_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "agent_internal_secret", SecretStr("test-secret-xyz"))
    agent_headers = {"X-Agent-Secret": "test-secret-xyz"}
    client, user_id = await _register_and_login("fav-rest-names@example.com")

    order_repo = get_order_repository()
    base = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    o1 = await order_repo.create_order(
        user_id,
        provider="SWIGGY",
        provider_order_ref="ref-a",
        idempotency_key="idem-a",
        status="SIMULATED",
        total_paise=28000,
        restaurant_id="rest_bawarchi",
        restaurant_name="Bawarchi Biryani",
        placed_at=base,
        items=[("bir_01", "Chicken Dum Biryani", 1, 28000)],
    )
    o2 = await order_repo.create_order(
        user_id,
        provider="SWIGGY",
        provider_order_ref="ref-b",
        idempotency_key="idem-b",
        status="SIMULATED",
        total_paise=16000,
        restaurant_id="rest_sagar",
        restaurant_name="Sagar Ratna",
        placed_at=base + timedelta(days=1),
        items=[("dos_01", "Masala Dosa", 1, 16000)],
    )
    # Newer order for rest_sagar renamed -> latest name must win
    o3 = await order_repo.create_order(
        user_id,
        provider="SWIGGY",
        provider_order_ref="ref-c",
        idempotency_key="idem-c",
        status="SIMULATED",
        total_paise=16000,
        restaurant_id="rest_sagar",
        restaurant_name="Sagar Ratna Express",
        placed_at=base + timedelta(days=2),
        items=[("dos_01", "Masala Dosa", 1, 16000)],
    )
    # Favorite dish with no matching order -> restaurant_name must be None
    await get_favorite_repository().add_dish(
        user_id,
        provider="SWIGGY",
        restaurant_id="rest_unknown",
        item_id="unk_01",
        name="Mystery Soup",
        price_paise=12000,
    )

    r1 = client.post(
        "/api/internal/favorites/from-order",
        json={"user_id": user_id, "order_id": o1.id},
        headers=agent_headers,
    )
    assert r1.status_code == 200
    assert r1.json()[0]["restaurant_name"] == "Bawarchi Biryani"

    r2 = client.post(
        "/api/internal/favorites/from-order",
        json={"user_id": user_id, "order_id": o2.id},
        headers=agent_headers,
    )
    assert r2.status_code == 200
    assert r2.json()[0]["restaurant_name"] == "Sagar Ratna"

    r3 = client.post(
        "/api/internal/favorites/from-order",
        json={"user_id": user_id, "order_id": o3.id},
        headers=agent_headers,
    )
    assert r3.status_code == 200
    assert r3.json()[0]["restaurant_name"] == "Sagar Ratna Express"

    prof = client.get(f"/api/internal/taste-profile/{user_id}", headers=agent_headers)
    assert prof.status_code == 200
    by_item = {d["item_id"]: d for d in prof.json()["favorite_dishes"]}
    assert by_item["bir_01"]["restaurant_name"] == "Bawarchi Biryani"
    assert by_item["dos_01"]["restaurant_name"] == "Sagar Ratna Express"
    assert by_item["unk_01"]["restaurant_name"] is None
