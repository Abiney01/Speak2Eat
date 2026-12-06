"""Hermetic tests for scripts/migrate_order_status_enum.py."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

import pytest

from scripts import migrate_order_status_enum


class _FakeEnumDB:
    """In-memory fake DB simulating OrderStatus enum, default, and order rows."""

    def __init__(self, statuses: list[str]) -> None:
        self.enum_labels = ["PLACED", "DELIVERED", "SIMULATED", "FAILED", "CANCELLED"]
        self.new_enum_labels: list[str] | None = None
        self.column_default: str | None = "'PLACED'::\"OrderStatus\""
        self.rows: list[dict[str, Any]] = [
            {"id": idx + 1, "status": st} for idx, st in enumerate(statuses)
        ]
        self.executed: list[str] = []
        self._connected = True
        self._snapshot: tuple[list[str], str | None, list[dict[str, Any]]] | None = None

    def is_connected(self) -> bool:
        return self._connected

    async def disconnect(self) -> None:
        self._connected = False

    @asynccontextmanager
    async def tx(self) -> Any:
        self._snapshot = (
            list(self.enum_labels),
            self.column_default,
            [dict(r) for r in self.rows],
        )
        try:
            yield self
        except Exception:
            if self._snapshot is not None:
                self.enum_labels, self.column_default, self.rows = self._snapshot
                self.new_enum_labels = None
            raise

    async def query_raw(self, query: str, *args: Any) -> list[dict[str, Any]]:
        q = " ".join(query.split())
        if "FROM pg_enum" in q:
            return [{"enumlabel": lbl} for lbl in self.enum_labels]
        if "WHERE status::text IN ('DELIVERED', 'CANCELLED')" in q:
            counts: dict[str, int] = {}
            for r in self.rows:
                if r["status"] in {"DELIVERED", "CANCELLED"}:
                    counts[r["status"]] = counts.get(r["status"], 0) + 1
            return [{"status": k, "cnt": v} for k, v in counts.items()]
        raise AssertionError(f"Unexpected query_raw: {q}")

    async def execute_raw(self, query: str, *args: Any) -> int:
        q = " ".join(query.split())
        self.executed.append(q)
        if q == "LOCK TABLE orders IN ACCESS EXCLUSIVE MODE":
            return 0
        if q == "ALTER TABLE orders ALTER COLUMN status DROP DEFAULT":
            self.column_default = None
            return 0
        if q.startswith('CREATE TYPE "OrderStatus_new" AS ENUM'):
            self.new_enum_labels = ["SIMULATED", "PLACED", "FAILED"]
            return 0
        if q.startswith('ALTER TABLE orders ALTER COLUMN status TYPE "OrderStatus_new"'):
            assert self.new_enum_labels is not None
            for r in self.rows:
                if r["status"] not in self.new_enum_labels:
                    raise RuntimeError(f"invalid input value for enum: {r['status']}")
            return 0
        if q == 'DROP TYPE "OrderStatus"':
            return 0
        if q == 'ALTER TYPE "OrderStatus_new" RENAME TO "OrderStatus"':
            assert self.new_enum_labels is not None
            self.enum_labels = self.new_enum_labels
            self.new_enum_labels = None
            return 0
        raise AssertionError(f"Unexpected execute_raw: {q}")


@pytest.mark.asyncio
async def test_migrate_order_status_enum_success_and_idempotent(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_db = _FakeEnumDB(["PLACED", "SIMULATED", "FAILED"])

    async def _noop_ensure() -> None:
        return None

    monkeypatch.setattr(migrate_order_status_enum, "db", fake_db)
    monkeypatch.setattr(migrate_order_status_enum, "ensure_db_connected", _noop_ensure)

    await migrate_order_status_enum.run_migration(apply=True)
    assert fake_db.enum_labels == ["SIMULATED", "PLACED", "FAILED"]
    assert fake_db.column_default is None
    assert [r["status"] for r in fake_db.rows] == ["PLACED", "SIMULATED", "FAILED"]
    assert fake_db.executed[0] == "LOCK TABLE orders IN ACCESS EXCLUSIVE MODE"

    # Re-run is idempotent
    capsys.readouterr()
    await migrate_order_status_enum.run_migration(apply=True)
    assert "already migrated" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_migrate_order_status_enum_aborts_on_delivered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_db = _FakeEnumDB(["PLACED", "DELIVERED"])

    async def _noop_ensure() -> None:
        return None

    monkeypatch.setattr(migrate_order_status_enum, "db", fake_db)
    monkeypatch.setattr(migrate_order_status_enum, "ensure_db_connected", _noop_ensure)

    with pytest.raises(RuntimeError, match="forbidden rows exist"):
        await migrate_order_status_enum.run_migration(apply=True)

    # Rolled back completely
    assert fake_db.enum_labels == ["PLACED", "DELIVERED", "SIMULATED", "FAILED", "CANCELLED"]
    assert fake_db.column_default == "'PLACED'::\"OrderStatus\""
