"""Hermetic tests for scripts/backfill_orders.py."""

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Any

import pytest

from scripts import backfill_orders


def test_decimal_rupees_to_paise_rounding_and_large_values() -> None:
    """Verify exact Decimal ROUND_HALF_UP conversion without float drift."""
    assert backfill_orders.decimal_rupees_to_paise(Decimal("0.005")) == 1
    assert backfill_orders.decimal_rupees_to_paise(Decimal("0.995")) == 100
    assert backfill_orders.decimal_rupees_to_paise(Decimal("240.00")) == 24000
    assert backfill_orders.decimal_rupees_to_paise(Decimal("99999999.99")) == 9999999999
    assert backfill_orders.decimal_rupees_to_paise(Decimal("1234567.89")) == 123456789


class _FakeLegacyDB:
    """In-memory fake Prisma-like DB supporting the backfill SQL queries."""

    def __init__(self) -> None:
        self.orders: list[dict[str, Any]] = [
            # 1: null idempotency_key, DELIVERED, matching total (2 * 120.00 = 240.00)
            {
                "id": 1,
                "status": "DELIVERED",
                "total": Decimal("240.00"),
                "total_paise": None,
                "idempotency_key": None,
                "restaurant_id": None,
                "restaurant_name": None,
            },
            # 2: CANCELLED, total mismatch (total=500.00, lines=350.00)
            {
                "id": 2,
                "status": "CANCELLED",
                "total": Decimal("500.00"),
                "total_paise": None,
                "idempotency_key": None,
                "restaurant_id": None,
                "restaurant_name": None,
            },
            # 3: PLACED, order with no items (total=100.00, lines=0)
            {
                "id": 3,
                "status": "PLACED",
                "total": Decimal("100.00"),
                "total_paise": None,
                "idempotency_key": "existing-key-3",
                "restaurant_id": None,
                "restaurant_name": None,
            },
        ]
        self.items: list[dict[str, Any]] = [
            {"id": 10, "order_id": 1, "quantity": 2, "price": Decimal("120.00"), "price_paise": None, "item_id": None},
            {"id": 11, "order_id": 2, "quantity": 1, "price": Decimal("350.00"), "price_paise": None, "item_id": None},
        ]
        self._connected = True

    def is_connected(self) -> bool:
        return self._connected

    async def disconnect(self) -> None:
        self._connected = False

    @asynccontextmanager
    async def tx(self) -> Any:
        yield self

    async def query_raw(self, query: str, *args: Any) -> list[dict[str, Any]]:
        q = " ".join(query.split())
        if "FROM information_schema.columns" in q:
            table = args[0]
            if table == "orders":
                return [{"column_name": k} for k in self.orders[0]]
            return [{"column_name": k} for k in self.items[0]]
        if q == "SELECT COUNT(*)::int AS cnt FROM orders":
            return [{"cnt": len(self.orders)}]
        if q == "SELECT COUNT(*)::int AS cnt FROM order_items":
            return [{"cnt": len(self.items)}]
        m = re.match(r"SELECT COUNT\(\*\)::int AS cnt FROM (\w+) WHERE (\w+) IS NULL", q)
        if m:
            table, col = m.group(1), m.group(2)
            rows = self.orders if table == "orders" else self.items
            return [{"cnt": sum(1 for r in rows if r[col] is None)}]
        if "status::text IN ('DELIVERED', 'CANCELLED')" in q:
            return [{"cnt": sum(1 for r in self.orders if r["status"] in {"DELIVERED", "CANCELLED"})}]
        if "FROM orders o LEFT JOIN order_items i" in q:
            mismatches = []
            for o in self.orders:
                tot = o["total_paise"] if o["total_paise"] is not None else backfill_orders.decimal_rupees_to_paise(o["total"])
                lines_sum = sum(
                    (i["price_paise"] if i["price_paise"] is not None else backfill_orders.decimal_rupees_to_paise(i["price"]))
                    * i["quantity"]
                    for i in self.items
                    if i["order_id"] == o["id"]
                )
                if tot != lines_sum:
                    mismatches.append({"id": o["id"]})
            return mismatches
        if "SELECT id, total::text AS total_txt FROM orders" in q:
            return [{"id": o["id"], "total_txt": str(o["total"])} for o in self.orders if o["total_paise"] is None]
        if "SELECT id, price::text AS price_txt FROM order_items" in q:
            return [{"id": i["id"], "price_txt": str(i["price"])} for i in self.items if i["price_paise"] is None]
        raise AssertionError(f"Unexpected query_raw: {q}")

    async def execute_raw(self, query: str, *args: Any) -> int:
        q = " ".join(query.split())
        if q == "UPDATE orders SET total_paise = $1 WHERE id = $2":
            for o in self.orders:
                if o["id"] == args[1]:
                    o["total_paise"] = args[0]
            return 1
        if "SET idempotency_key = 'legacy-' || id::text" in q:
            for o in self.orders:
                if o["idempotency_key"] is None:
                    o["idempotency_key"] = f"legacy-{o['id']}"
            return len(self.orders)
        if "SET restaurant_id = $1" in q:
            for o in self.orders:
                if o["restaurant_id"] is None:
                    o["restaurant_id"] = args[0]
            return len(self.orders)
        if "SET restaurant_name = $1" in q:
            for o in self.orders:
                if o["restaurant_name"] is None:
                    o["restaurant_name"] = args[0]
            return len(self.orders)
        if "SET status = 'PLACED'" in q:
            for o in self.orders:
                if o["status"] == "DELIVERED":
                    o["status"] = "PLACED"
            return 1
        if "SET status = 'FAILED'" in q:
            for o in self.orders:
                if o["status"] == "CANCELLED":
                    o["status"] = "FAILED"
            return 1
        if q == "UPDATE order_items SET price_paise = $1 WHERE id = $2":
            for i in self.items:
                if i["id"] == args[1]:
                    i["price_paise"] = args[0]
            return 1
        if "SET item_id = 'legacy-' || id::text" in q:
            for i in self.items:
                if i["item_id"] is None:
                    i["item_id"] = f"legacy-{i['id']}"
            return len(self.items)
        raise AssertionError(f"Unexpected execute_raw: {q}")


@pytest.mark.asyncio
async def test_backfill_legacy_fixture_dry_run_and_apply(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify dry-run flags mismatches without mutating, and apply backfills + verifies zero nulls."""
    fake_db = _FakeLegacyDB()

    async def _noop_ensure() -> None:
        return None

    monkeypatch.setattr(backfill_orders, "db", fake_db)
    monkeypatch.setattr(backfill_orders, "ensure_db_connected", _noop_ensure)

    # Dry-run: flags orders 2 (total mismatch) and 3 (no items, total=100 != 0), makes no edits
    await backfill_orders.run_backfill(apply=False)
    out = capsys.readouterr().out
    assert "order_ids=[2, 3]" in out
    assert fake_db.orders[0]["total_paise"] is None

    # Apply: populates all nulls, remaps DELIVERED->PLACED and CANCELLED->FAILED, leaves totals untouched
    await backfill_orders.run_backfill(apply=True)
    out_apply = capsys.readouterr().out
    assert "zero nulls remaining" in out_apply

    assert fake_db.orders[0]["status"] == "PLACED"
    assert fake_db.orders[0]["total_paise"] == 24000
    assert fake_db.orders[0]["idempotency_key"] == "legacy-1"
    assert fake_db.orders[0]["restaurant_id"] == backfill_orders.LEGACY_RESTAURANT_ID
    assert fake_db.orders[1]["status"] == "FAILED"
    assert fake_db.orders[1]["total_paise"] == 50000
    assert fake_db.orders[2]["idempotency_key"] == "existing-key-3"
    assert fake_db.items[0]["price_paise"] == 12000
    assert fake_db.items[0]["item_id"] == "legacy-10"
