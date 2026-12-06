"""Explicit, guarded SQL migration to narrow OrderStatus to (SIMULATED, PLACED, FAILED).

Usage:
    uv run python scripts/migrate_order_status_enum.py --dry-run
    uv run python scripts/migrate_order_status_enum.py --apply
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any

# Ensure `app` is importable when run from `backend/`
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.session import db, ensure_db_connected

TARGET_ENUM_VALUES: tuple[str, ...] = ("SIMULATED", "PLACED", "FAILED")
FORBIDDEN_ENUM_VALUES: tuple[str, ...] = ("DELIVERED", "CANCELLED")

MIGRATION_STATEMENTS: tuple[str, ...] = (
    "LOCK TABLE orders IN ACCESS EXCLUSIVE MODE",
    'ALTER TABLE orders ALTER COLUMN status DROP DEFAULT',
    'CREATE TYPE "OrderStatus_new" AS ENUM (\'SIMULATED\', \'PLACED\', \'FAILED\')',
    'ALTER TABLE orders ALTER COLUMN status TYPE "OrderStatus_new" USING status::text::"OrderStatus_new"',
    'DROP TYPE "OrderStatus"',
    'ALTER TYPE "OrderStatus_new" RENAME TO "OrderStatus"',
)


async def _get_enum_labels(conn: Any) -> list[str]:
    rows = await conn.query_raw(
        """
        SELECT e.enumlabel
        FROM pg_enum e
        JOIN pg_type t ON e.enumtypid = t.oid
        WHERE t.typname = 'OrderStatus'
        ORDER BY e.enumsortorder
        """
    )
    return [str(r["enumlabel"]) for r in rows]


async def _count_forbidden_rows(conn: Any) -> dict[str, int]:
    rows = await conn.query_raw(
        """
        SELECT status::text AS status, COUNT(*)::int AS cnt
        FROM orders
        WHERE status::text IN ('DELIVERED', 'CANCELLED')
        GROUP BY status::text
        """
    )
    return {str(r["status"]): int(r["cnt"]) for r in rows}


async def run_migration(*, apply: bool) -> None:
    await ensure_db_connected()
    try:
        labels = await _get_enum_labels(db)
        if set(labels) == set(TARGET_ENUM_VALUES):
            print("already migrated")
            return

        forbidden = await _count_forbidden_rows(db)
        print(f"Current OrderStatus labels: {labels}")
        print(f"Pre-check rows with DELIVERED/CANCELLED: {forbidden}")

        if not apply:
            print("Planned SQL (inside one transaction):")
            for stmt in MIGRATION_STATEMENTS:
                print(f"  {stmt};")
            print("Dry-run only: no database changes made.")
            return

        async with db.tx() as tx:
            await tx.execute_raw(MIGRATION_STATEMENTS[0])
            tx_labels = await _get_enum_labels(tx)
            if set(tx_labels) == set(TARGET_ENUM_VALUES):
                print("already migrated")
                return

            tx_forbidden = await _count_forbidden_rows(tx)
            if tx_forbidden:
                raise RuntimeError(
                    f"Aborting OrderStatus migration: forbidden rows exist: {tx_forbidden}"
                )

            for stmt in MIGRATION_STATEMENTS[1:]:
                await tx.execute_raw(stmt)

        print("OrderStatus enum migrated to ('SIMULATED', 'PLACED', 'FAILED') and default dropped.")
    finally:
        if db.is_connected():
            await db.disconnect()


def main() -> None:
    parser = argparse.ArgumentParser(description="Narrow OrderStatus enum safely.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true", help="Inspect enum and print SQL.")
    group.add_argument("--apply", action="store_true", help="Apply migration inside one transaction.")
    args = parser.parse_args()
    asyncio.run(run_migration(apply=args.apply))


if __name__ == "__main__":
    main()
