"""Data-safe backfill script for Order and OrderItem paise/metadata columns.

Policy for legacy rows:
- Null `idempotency_key`: deterministic `'legacy-<id>'`.
- Status mapping: `DELIVERED` -> `PLACED` (completed real order), `CANCELLED` -> `FAILED` (aborted order).
- Money conversion: exact `Decimal` arithmetic (`ROUND_HALF_UP`), never `float`.
  Old `OrderItem.price` is per-unit (rupees), matching `sum(price_paise * quantity)`.
- Placeholder restaurant fields: `restaurant_id='legacy'`, `restaurant_name='Legacy order (restaurant unknown)'`,
  and `order_items.item_id='legacy-<id>'`.
- Legacy orders whose `total_paise` != `SUM(price_paise * quantity)` are flagged in output, not rejected or altered.

Usage:
    uv run python scripts/backfill_orders.py --dry-run
    uv run python scripts/backfill_orders.py --apply
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

# Ensure `app` is importable when run from `backend/`
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.session import db, ensure_db_connected

LEGACY_RESTAURANT_ID = "legacy"
LEGACY_RESTAURANT_NAME = "Legacy order (restaurant unknown)"


def decimal_rupees_to_paise(value: Decimal | str | int) -> int:
    """Convert a Decimal rupee amount to integer paise using ROUND_HALF_UP (never float)."""
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    return int((dec * Decimal(100)).to_integral_value(rounding=ROUND_HALF_UP))


async def _existing_columns(conn: Any, table_name: str) -> set[str]:
    rows = await conn.query_raw(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = $1
        """,
        table_name,
    )
    return {str(r["column_name"]) for r in rows}


async def _collect_counts(conn: Any, order_cols: set[str], item_cols: set[str]) -> dict[str, int]:
    order_count = (await conn.query_raw("SELECT COUNT(*)::int AS cnt FROM orders"))[0]["cnt"]
    item_count = (await conn.query_raw("SELECT COUNT(*)::int AS cnt FROM order_items"))[0]["cnt"]

    async def _null_count(table: str, col: str, cols: set[str], fallback: int) -> int:
        if col not in cols:
            return fallback
        return (await conn.query_raw(f"SELECT COUNT(*)::int AS cnt FROM {table} WHERE {col} IS NULL"))[0]["cnt"]

    status_map = (
        await conn.query_raw(
            "SELECT COUNT(*)::int AS cnt FROM orders WHERE status::text IN ('DELIVERED', 'CANCELLED')"
        )
    )[0]["cnt"]

    return {
        "orders": order_count,
        "order_items": item_count,
        "null_total_paise": await _null_count("orders", "total_paise", order_cols, order_count),
        "null_idempotency_key": await _null_count("orders", "idempotency_key", order_cols, order_count),
        "null_restaurant_id": await _null_count("orders", "restaurant_id", order_cols, order_count),
        "null_restaurant_name": await _null_count("orders", "restaurant_name", order_cols, order_count),
        "legacy_status_map": status_map,
        "null_price_paise": await _null_count("order_items", "price_paise", item_cols, item_count),
        "null_item_id": await _null_count("order_items", "item_id", item_cols, item_count),
    }


async def _find_total_mismatches(conn: Any, order_cols: set[str], item_cols: set[str]) -> list[int]:
    """Return order IDs whose total_paise != SUM(price_paise * quantity) (using legacy cols if needed)."""
    total_expr = (
        "COALESCE(o.total_paise, ROUND(o.total * 100)::int)"
        if "total_paise" in order_cols and "total" in order_cols
        else ("o.total_paise" if "total_paise" in order_cols else "ROUND(o.total * 100)::int")
    )
    price_expr = (
        "COALESCE(i.price_paise, ROUND(i.price * 100)::int)"
        if "price_paise" in item_cols and "price" in item_cols
        else ("i.price_paise" if "price_paise" in item_cols else "ROUND(i.price * 100)::int")
    )
    rows = await conn.query_raw(
        f"""
        SELECT o.id
        FROM orders o
        LEFT JOIN order_items i ON i.order_id = o.id
        GROUP BY o.id, {total_expr}
        HAVING {total_expr} <> COALESCE(SUM({price_expr} * i.quantity), 0)
        ORDER BY o.id
        """
    )
    return [int(r["id"]) for r in rows]


async def run_backfill(*, apply: bool) -> None:
    await ensure_db_connected()
    try:
        order_cols = await _existing_columns(db, "orders")
        item_cols = await _existing_columns(db, "order_items")

        before = await _collect_counts(db, order_cols, item_cols)
        print(f"Before counts: {before}")

        mismatches = await _find_total_mismatches(db, order_cols, item_cols)
        if mismatches:
            print(f"WARNING: legacy total != sum(lines) for order_ids={mismatches} (flagged only, not modified)")

        if not apply:
            print("Dry-run only: no database changes made.")
            return

        async with db.tx() as tx:
            if "total_paise" in order_cols and "total" in order_cols:
                rows = await tx.query_raw(
                    "SELECT id, total::text AS total_txt FROM orders WHERE total_paise IS NULL AND total IS NOT NULL"
                )
                for row in rows:
                    paise = decimal_rupees_to_paise(Decimal(row["total_txt"]))
                    await tx.execute_raw(
                        "UPDATE orders SET total_paise = $1 WHERE id = $2",
                        paise,
                        int(row["id"]),
                    )
            if "idempotency_key" in order_cols:
                await tx.execute_raw(
                    "UPDATE orders SET idempotency_key = 'legacy-' || id::text WHERE idempotency_key IS NULL"
                )
            if "restaurant_id" in order_cols:
                await tx.execute_raw(
                    "UPDATE orders SET restaurant_id = $1 WHERE restaurant_id IS NULL",
                    LEGACY_RESTAURANT_ID,
                )
            if "restaurant_name" in order_cols:
                await tx.execute_raw(
                    "UPDATE orders SET restaurant_name = $1 WHERE restaurant_name IS NULL",
                    LEGACY_RESTAURANT_NAME,
                )
            await tx.execute_raw(
                "UPDATE orders SET status = 'PLACED'::\"OrderStatus\" WHERE status::text = 'DELIVERED'"
            )
            await tx.execute_raw(
                "UPDATE orders SET status = 'FAILED'::\"OrderStatus\" WHERE status::text = 'CANCELLED'"
            )
            if "price_paise" in item_cols and "price" in item_cols:
                rows = await tx.query_raw(
                    "SELECT id, price::text AS price_txt FROM order_items WHERE price_paise IS NULL AND price IS NOT NULL"
                )
                for row in rows:
                    paise = decimal_rupees_to_paise(Decimal(row["price_txt"]))
                    await tx.execute_raw(
                        "UPDATE order_items SET price_paise = $1 WHERE id = $2",
                        paise,
                        int(row["id"]),
                    )
            if "item_id" in item_cols:
                await tx.execute_raw(
                    "UPDATE order_items SET item_id = 'legacy-' || id::text WHERE item_id IS NULL"
                )

            after = await _collect_counts(tx, order_cols, item_cols)
            print(f"After counts: {after}")

            remaining = {
                k: v
                for k, v in after.items()
                if k not in {"orders", "order_items"} and v > 0
            }
            if remaining:
                raise RuntimeError(f"Backfill verification failed; non-zero nulls/legacy statuses remain: {remaining}")

        print("Backfill applied and verified (zero nulls remaining).")
    finally:
        if db.is_connected():
            await db.disconnect()


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill Order and OrderItem columns.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true", help="Inspect rows without writing.")
    group.add_argument("--apply", action="store_true", help="Apply backfill inside a transaction.")
    args = parser.parse_args()
    asyncio.run(run_backfill(apply=args.apply))


if __name__ == "__main__":
    main()
