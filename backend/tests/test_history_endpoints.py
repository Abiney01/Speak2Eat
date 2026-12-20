"""Tests for internal usual, past-orders, and pairings endpoints."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.db.repositories.favorites import (
    InMemoryFavoriteRepository,
    set_favorite_repository,
)
from app.db.repositories.orders import InMemoryOrderRepository, set_order_repository
from app.main import app
from app.settings import settings

AGENT_SECRET = "test-agent-secret-0123456789abcdef012345"
HEADERS = {"X-Agent-Secret": AGENT_SECRET}


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "agent_internal_secret", SecretStr(AGENT_SECRET))
    order_repo = InMemoryOrderRepository()
    fav_repo = InMemoryFavoriteRepository()
    set_order_repository(order_repo)
    set_favorite_repository(fav_repo)
    with TestClient(app) as tc:
        yield tc


async def _seed_order(
    user_id: int,
    key: str,
    *,
    restaurant_id: str,
    restaurant_name: str,
    items: list[tuple[str, str, int, int]],
    placed_at: datetime,
    status: str = "SIMULATED",
    provider: str = "SWIGGY",
) -> None:
    from app.db.repositories.orders import get_order_repository

    total = sum(qty * price for _, _, qty, price in items)
    await get_order_repository().create_order(
        user_id,
        provider=provider,
        provider_order_ref=f"ref-{key}",
        idempotency_key=key,
        status=status,
        total_paise=total,
        restaurant_id=restaurant_id,
        restaurant_name=restaurant_name,
        items=items,
        placed_at=placed_at,
    )


def test_usual_no_history_returns_none(client: TestClient) -> None:
    resp = client.get("/api/internal/usual/42", headers=HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["confidence"] == "none"
    assert body["items"] == []
    assert body["timesOrdered"] == 0
    assert "price" not in str(body).lower()


def test_internal_endpoints_require_secret(client: TestClient) -> None:
    assert client.get("/api/internal/usual/1").status_code in (401, 403)
    assert client.get("/api/internal/past-orders/1").status_code in (401, 403)
    assert client.get("/api/internal/pairings/1?item_id=dosa-masala").status_code in (401, 403)


@pytest.mark.asyncio
async def test_usual_repeated_set_excludes_failed_and_ties_by_recency(client: TestClient) -> None:
    base = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    set_a = [("dosa-masala", "Masala Dosa", 1, 14000), ("coffee-filter", "Filter Coffee", 1, 6000)]
    set_b = [("idli-sambar", "Idli Sambar", 2, 9000)]

    # Set A ordered twice (older)
    await _seed_order(1, "a1", restaurant_id="rest-sagar", restaurant_name="Sagar Ratna", items=set_a, placed_at=base)
    await _seed_order(1, "a2", restaurant_id="rest-sagar", restaurant_name="Sagar Ratna", items=set_a, placed_at=base + timedelta(days=1))
    # Set B ordered twice (more recent -> should win tie)
    await _seed_order(1, "b1", restaurant_id="rest-sagar", restaurant_name="Sagar Ratna", items=set_b, placed_at=base + timedelta(days=2))
    await _seed_order(1, "b2", restaurant_id="rest-sagar", restaurant_name="Sagar Ratna", items=set_b, placed_at=base + timedelta(days=3))
    # FAILED orders must be excluded even if repeated 3 times
    set_f = [("vada-medu", "Medu Vada", 1, 9500)]
    for idx in range(3):
        await _seed_order(
            1,
            f"f{idx}:failed",
            restaurant_id="rest-sagar",
            restaurant_name="Sagar Ratna",
            items=set_f,
            placed_at=base + timedelta(days=4 + idx),
            status="FAILED",
        )

    resp = client.get("/api/internal/usual/1", headers=HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["confidence"] == "repeated"
    assert body["restaurantId"] == "rest-sagar"
    assert body["timesOrdered"] == 2
    assert [i["itemId"] for i in body["items"]] == ["idli-sambar"]
    assert "price" not in str(body).lower()


@pytest.mark.asyncio
async def test_usual_restaurant_only_fallback_and_named_scope(client: TestClient) -> None:
    base = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    # 3 different item sets at Sagar Ratna -> no set repeats -> restaurant_only fallback
    await _seed_order(2, "s1", restaurant_id="rest-sagar", restaurant_name="Sagar Ratna", items=[("dosa-masala", "Masala Dosa", 1, 14000)], placed_at=base)
    await _seed_order(2, "s2", restaurant_id="rest-sagar", restaurant_name="Sagar Ratna", items=[("dosa-masala", "Masala Dosa", 1, 14000), ("coffee-filter", "Filter Coffee", 1, 6000)], placed_at=base + timedelta(days=1))
    await _seed_order(2, "s3", restaurant_id="rest-sagar", restaurant_name="Sagar Ratna", items=[("dosa-masala", "Masala Dosa", 1, 14000), ("idli-sambar", "Idli Sambar", 1, 9000)], placed_at=base + timedelta(days=2))
    # 1 order at Punjab Grill
    await _seed_order(2, "p1", restaurant_id="rest-punjab", restaurant_name="Punjab Grill", items=[("paneer-tikka", "Paneer Tikka", 1, 26000)], placed_at=base + timedelta(days=3))

    # Unscoped: Sagar Ratna is most frequent
    resp = client.get("/api/internal/usual/2", headers=HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["confidence"] == "restaurant_only"
    assert body["restaurantId"] == "rest-sagar"
    assert len(body["items"]) == 2
    assert body["items"][0]["itemId"] == "dosa-masala"

    # Scoped by restaurant_name
    resp_punjab = client.get("/api/internal/usual/2", params={"restaurant_name": "Punjab Grill"}, headers=HEADERS)
    assert resp_punjab.status_code == 200
    body_punjab = resp_punjab.json()
    assert body_punjab["restaurantId"] == "rest-punjab"
    assert [i["itemId"] for i in body_punjab["items"]] == ["paneer-tikka"]


@pytest.mark.asyncio
async def test_past_orders_and_pairings_threshold_and_isolation(client: TestClient) -> None:
    base = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    # User 3: dosa + coffee co-occur twice, dosa + vada co-occur once
    await _seed_order(
        3,
        "o1",
        restaurant_id="rest-sagar",
        restaurant_name="Sagar Ratna",
        items=[("dosa-masala", "Masala Dosa", 1, 14000), ("coffee-filter", "Filter Coffee", 1, 6000)],
        placed_at=base,
    )
    await _seed_order(
        3,
        "o2",
        restaurant_id="rest-sagar",
        restaurant_name="Sagar Ratna",
        items=[
            ("dosa-masala", "Masala Dosa", 1, 14000),
            ("coffee-filter", "Filter Coffee", 1, 6000),
            ("vada-medu", "Medu Vada", 1, 9500),
        ],
        placed_at=base + timedelta(days=1),
    )
    # Another user's order must not leak into user 3's pairings
    await _seed_order(
        99,
        "other1",
        restaurant_id="rest-sagar",
        restaurant_name="Sagar Ratna",
        items=[("dosa-masala", "Masala Dosa", 1, 14000), ("vada-medu", "Medu Vada", 1, 9500)],
        placed_at=base + timedelta(days=2),
    )

    past_resp = client.get("/api/internal/past-orders/3?limit=5", headers=HEADERS)
    assert past_resp.status_code == 200
    past = past_resp.json()
    assert len(past) == 2
    assert "price" not in str(past).lower()

    pair_resp = client.get("/api/internal/pairings/3?item_id=dosa-masala", headers=HEADERS)
    assert pair_resp.status_code == 200
    pairs = pair_resp.json()
    assert [p["itemId"] for p in pairs] == ["coffee-filter"]
    assert pairs[0]["coOccurrenceCount"] == 2
