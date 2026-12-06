"""Tests for deprecated Order.total/OrderItem.price isolation and DB CHECK constraints."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_APP = REPO_ROOT / "backend" / "app"


def test_no_deprecated_order_total_or_item_price_in_app_code() -> None:
    """Fail if backend/app code reads or writes deprecated Order.total or OrderItem.price."""
    order_files = [
        BACKEND_APP / "db" / "repositories" / "orders.py",
        BACKEND_APP / "services" / "orders.py",
        BACKEND_APP / "api" / "orders.py",
    ]
    forbidden_patterns = (
        re.compile(r"\brow\.total\b"),
        re.compile(r"\bitem\.price\b"),
        re.compile(r'["\']total["\']\s*:'),
        re.compile(r'["\']price["\']\s*:'),
        re.compile(r"\bpaise_to_rupees_decimal\b"),
    )
    for path in order_files:
        text = path.read_text(encoding="utf-8")
        # Strip docstring/comment lines so explanatory deprecation comments are allowed
        code_lines = [
            line for line in text.splitlines()
            if not line.lstrip().startswith("#") and 'orders.total' not in line and 'order_items.price' not in line
        ]
        code = "\n".join(code_lines)
        for pat in forbidden_patterns:
            assert not pat.search(code), f"Deprecated Order.total/OrderItem.price reference {pat.pattern!r} in {path}"


def test_init_scripts_include_table_scoped_order_check_constraints() -> None:
    """Both init.sh and init.ps1 must run scripts/db_constraints.sql after prisma db push."""
    sql_text = (REPO_ROOT / "scripts" / "db_constraints.sql").read_text(encoding="utf-8")
    assert "conrelid = 'order_items'::regclass" in sql_text
    assert "conrelid = 'orders'::regclass" in sql_text
    assert "CHECK (quantity > 0)" in sql_text
    assert "CHECK (price_paise >= 0)" in sql_text
    assert "CHECK (total_paise >= 0)" in sql_text
    for rel in ("scripts/init.sh", "scripts/init.ps1"):
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert "prisma db push" in text
        assert "db_constraints.sql" in text


@pytest.mark.asyncio
async def test_postgres_check_constraints_reject_invalid_values() -> None:
    """Verify Postgres rejects quantity=0, negative price_paise, and negative total_paise."""
    test_db_url = os.environ.get("TEST_DATABASE_URL")
    if not test_db_url:
        pytest.skip("TEST_DATABASE_URL not set; skipping live Postgres CHECK constraint test")

    from prisma.errors import PrismaError

    from prisma import Prisma

    client = Prisma(datasource={"url": test_db_url})
    await client.connect()
    try:
        user = await client.user.create(
            data={
                "email": "check-constraint-test@example.com",
                "passwordHash": "not-a-real-hash",
            }
        )
        # Negative total_paise must fail
        with pytest.raises(PrismaError):
            await client.execute_raw(
                """
                INSERT INTO orders (user_id, provider, idempotency_key, status, total_paise, restaurant_id, restaurant_name)
                VALUES ($1, 'SIMULATED'::"Provider", 'k1', 'SIMULATED'::"OrderStatus", -1, 'r1', 'Rest')
                """,
                user.id,
            )

        # Valid order for item constraint checks
        rows = await client.query_raw(
            """
            INSERT INTO orders (user_id, provider, idempotency_key, status, total_paise, restaurant_id, restaurant_name)
            VALUES ($1, 'SWIGGY'::"Provider", 'k2', 'SIMULATED'::"OrderStatus", 1000, 'r1', 'Rest')
            RETURNING id
            """,
            user.id,
        )
        order_id = int(rows[0]["id"])

        # quantity = 0 must fail
        with pytest.raises(PrismaError):
            await client.execute_raw(
                """
                INSERT INTO order_items (order_id, item_id, name, quantity, price_paise)
                VALUES ($1, 'i1', 'Dosa', 0, 1000)
                """,
                order_id,
            )

        # negative price_paise must fail
        with pytest.raises(PrismaError):
            await client.execute_raw(
                """
                INSERT INTO order_items (order_id, item_id, name, quantity, price_paise)
                VALUES ($1, 'i1', 'Dosa', 1, -5)
                """,
                order_id,
            )
    finally:
        await client.disconnect()
