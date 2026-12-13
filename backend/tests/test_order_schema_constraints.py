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


@pytest.mark.asyncio
async def test_postgres_concurrent_duplicate_and_sequential_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real Postgres: asyncio.gather concurrent pair -> 201+200+1 row; sequential retry -> 200."""
    test_db_url = os.environ.get("TEST_DATABASE_URL")
    if not test_db_url:
        pytest.skip("TEST_DATABASE_URL not set; skipping live Postgres concurrency test")

    import asyncio
    from datetime import UTC, datetime

    from httpx import ASGITransport, AsyncClient
    from pydantic import SecretStr

    import app.db.repositories.orders as orders_repo_mod
    from app.db.session import db
    from app.main import app
    from app.settings import settings
    from prisma import Prisma

    client = Prisma(datasource={"url": test_db_url})
    await client.connect()
    monkeypatch.setattr(orders_repo_mod, "db", client)
    monkeypatch.setattr(settings, "ordering_mode", "simulated")
    monkeypatch.setattr(settings, "agent_internal_secret", SecretStr("pg-concurrent-secret-0123456789"))
    orig_repo = orders_repo_mod.get_order_repository()
    orders_repo_mod.set_order_repository(orders_repo_mod.PrismaOrderRepository())

    try:
        user = await client.user.create(
            data={
                "email": "pg-concurrent@example.com",
                "passwordHash": "not-a-real-hash",
            }
        )
        payload = {
            "user_id": user.id,
            "provider": "SWIGGY",
            "idempotency_key": "pg-race-key-1",
            "status": "SIMULATED",
            "total_paise": 24000,
            "fees_paise": 0,
            "restaurant_id": "rest-pg",
            "restaurant_name": "PG Kitchen",
            "placed_at": datetime.now(UTC).isoformat(),
            "items": [{"item_id": "i1", "name": "Dosa", "quantity": 2, "price_paise": 12000}],
        }
        headers = {"X-Agent-Secret": "pg-concurrent-secret-0123456789"}

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as ac:
            r1, r2 = await asyncio.gather(
                ac.post("/api/internal/orders", json=payload, headers=headers),
                ac.post("/api/internal/orders", json=payload, headers=headers),
            )
            statuses = sorted([r1.status_code, r2.status_code])
            assert statuses == [200, 201]
            assert r1.json() == r2.json()

            # Sequential retry of identical payload returns 200 with same body
            r3 = await ac.post("/api/internal/orders", json=payload, headers=headers)
            assert r3.status_code == 200
            assert r3.json() == r1.json()

            # Unknown user_id returns 422 (FK violation translated, not 500)
            r_fk = await ac.post(
                "/api/internal/orders",
                json={**payload, "user_id": 999999, "idempotency_key": "pg-fk-key"},
                headers=headers,
            )
            assert r_fk.status_code == 422

        count = await client.order.count(where={"userId": user.id})
        assert count == 1
    finally:
        orders_repo_mod.set_order_repository(orig_repo)
        if db.is_connected():
            await db.disconnect()
        await client.disconnect()


@pytest.mark.asyncio
async def test_postgres_transaction_rollback_on_item_check_violation() -> None:
    """Real Postgres: an item violating CHECK (quantity > 0) rolls back the parent order row."""
    test_db_url = os.environ.get("TEST_DATABASE_URL")
    if not test_db_url:
        pytest.skip("TEST_DATABASE_URL not set; skipping live Postgres rollback test")

    from prisma.errors import PrismaError

    from prisma import Prisma

    client = Prisma(datasource={"url": test_db_url})
    await client.connect()
    try:
        user = await client.user.create(
            data={
                "email": "pg-rollback@example.com",
                "passwordHash": "not-a-real-hash",
            }
        )
        with pytest.raises(PrismaError):
            async with client.tx() as tx:
                await tx.order.create(
                    data={
                        "userId": user.id,
                        "provider": "SWIGGY",
                        "idempotencyKey": "pg-rollback-key",
                        "status": "SIMULATED",
                        "totalPaise": 1000,
                        "restaurantId": "r1",
                        "restaurantName": "Rest",
                        "items": {
                            "create": [
                                {"itemId": "i1", "name": "Dosa", "quantity": 0, "pricePaise": 1000}
                            ]
                        },
                    }
                )
        assert await client.order.count(where={"userId": user.id}) == 0
    finally:
        await client.disconnect()
