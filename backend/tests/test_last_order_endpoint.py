"""Tests for get_last_order service (explicit SIMULATED/PLACED allowlist)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.db.repositories.orders import (
    OrderItemRecord,
    OrderRecord,
    set_order_repository,
)
from app.services.history import get_last_order


class _InMemoryOrderRepo:
    def __init__(self, orders: list[OrderRecord]) -> None:
        self._orders = orders

    async def list_by_user(self, user_id: int, *, limit: int = 50, offset: int = 0) -> tuple[list[OrderRecord], int]:
        rows = [o for o in self._orders if o.user_id == user_id]
        return rows[offset : offset + limit], len(rows)


def _order(
    order_id: int,
    *,
    status: str,
    rest_id: str,
    rest_name: str,
    item_id: str,
    item_name: str,
    total_paise: int,
    placed_at: datetime,
) -> OrderRecord:
    return OrderRecord(
        id=order_id,
        user_id=7,
        provider="SWIGGY",
        provider_order_ref=f"ref-{order_id}",
        idempotency_key=f"idem-{order_id}",
        status=status,
        total_paise=total_paise,
        restaurant_id=rest_id,
        restaurant_name=rest_name,
        mood_tags=[],
        placed_at=placed_at,
        items=[OrderItemRecord(id=order_id, order_id=order_id, item_id=item_id, name=item_name, quantity=1, price_paise=total_paise)],
    )


@pytest.mark.asyncio
async def test_get_last_order_returns_newest_successful_not_most_frequent_or_failed() -> None:
    now = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    orders = [
        _order(1, status="PLACED", rest_id="r1", rest_name="Dakshin", item_id="i1", item_name="Idli", total_paise=7000, placed_at=now - timedelta(days=5)),
        _order(2, status="PLACED", rest_id="r1", rest_name="Dakshin", item_id="i1", item_name="Idli", total_paise=7000, placed_at=now - timedelta(days=4)),
        _order(3, status="SIMULATED", rest_id="r2", rest_name="Amritsar", item_id="i2", item_name="Paneer", total_paise=25000, placed_at=now - timedelta(hours=1)),
        _order(4, status="FAILED", rest_id="r3", rest_name="Bad", item_id="i3", item_name="Fail", total_paise=10000, placed_at=now),
        _order(5, status="UNKNOWN_STATUS", rest_id="r4", rest_name="Weird", item_id="i4", item_name="Skip", total_paise=10000, placed_at=now + timedelta(minutes=1)),
    ]
    set_order_repository(_InMemoryOrderRepo(orders))  # type: ignore[arg-type]
    try:
        latest = await get_last_order(7)
        assert latest is not None
        assert latest.order_id == 3
        assert latest.restaurant_name == "Amritsar"
        assert latest.total_paise == 25000
        assert latest.status == "SIMULATED"
    finally:
        set_order_repository(None)
