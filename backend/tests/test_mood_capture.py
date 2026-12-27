"""Tests for persisting mood_tag on POST /api/internal/orders."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.orders import InternalCreateOrderRequest
from app.db.repositories.orders import (
    InMemoryOrderRepository,
    PrismaOrderRepository,
    set_order_repository,
)
from app.db.repositories.users import InMemoryUserRepository, set_user_repository
from app.main import app
from app.settings import settings

INTERNAL_SECRET = "test-internal-secret-value-1234567890"


@pytest.fixture
def client_and_repos(monkeypatch: pytest.MonkeyPatch):
    user_repo = InMemoryUserRepository()
    order_repo = InMemoryOrderRepository()
    set_user_repository(user_repo)
    set_order_repository(order_repo)
    monkeypatch.setattr(settings, "agent_internal_secret", SecretStr(INTERNAL_SECRET))
    monkeypatch.setattr(settings, "ordering_mode_raw", "simulated")
    settings._reparse()
    return TestClient(app), user_repo, order_repo


@pytest.mark.asyncio
async def test_internal_order_persists_valid_mood_tag_and_handles_missing_or_unknown(
    client_and_repos,
):
    client, user_repo, order_repo = client_and_repos
    user = await user_repo.create_user(email="mood@example.com", password_hash="hash")
    headers = {"X-Agent-Secret": INTERNAL_SECRET}
    base_payload = {
        "user_id": user.id,
        "provider": "SWIGGY",
        "status": "SIMULATED",
        "total_paise": 12000,
        "fees_paise": 0,
        "restaurant_id": "r1",
        "restaurant_name": "Dakshin Tiffin House",
        "placed_at": datetime.now(UTC).isoformat(),
        "items": [
            {"item_id": "i1", "name": "Masala dosa", "quantity": 1, "price_paise": 12000}
        ],
    }

    # 1. Valid lowercase mood from agent is normalized to COMFORT and saved
    r1 = client.post(
        "/api/internal/orders",
        json={**base_payload, "idempotency_key": "m-1", "mood_tag": "comfort"},
        headers=headers,
    )
    assert r1.status_code == 201, r1.text
    saved1 = await order_repo.get_by_idempotency_key(user.id, "m-1")
    assert saved1 is not None
    assert saved1.mood_tags == ["comfort"]

    # Also verify lowercase mood tag normalizes to enum COMFORT before hitting PrismaOrderRepository
    parsed = InternalCreateOrderRequest.model_validate(
        {**base_payload, "idempotency_key": "m-norm", "mood_tag": "comfort"}
    )
    assert parsed.mood_tag == "COMFORT"
    assert hasattr(PrismaOrderRepository, "create_order")

    # 2. No mood stays empty
    r2 = client.post(
        "/api/internal/orders",
        json={**base_payload, "idempotency_key": "m-2"},
        headers=headers,
    )
    assert r2.status_code == 201, r2.text
    saved2 = await order_repo.get_by_idempotency_key(user.id, "m-2")
    assert saved2 is not None
    assert saved2.mood_tags == []

    # 3. Unknown mood still saves the order with empty mood_tags
    r3 = client.post(
        "/api/internal/orders",
        json={**base_payload, "idempotency_key": "m-3", "mood_tag": "nostalgic"},
        headers=headers,
    )
    assert r3.status_code == 201, r3.text
    saved3 = await order_repo.get_by_idempotency_key(user.id, "m-3")
    assert saved3 is not None
    assert saved3.mood_tags == []
