"""Order history repository."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Protocol

from app.db.session import db, ensure_db_connected


@dataclass
class OrderItemRecord:
    """Line item belonging to an order."""

    id: int
    order_id: int
    name: str
    quantity: int
    price: Decimal


@dataclass
class OrderRecord:
    """Order history record."""

    id: int
    user_id: int
    provider: str
    provider_order_ref: str | None
    status: str
    total: Decimal
    placed_at: datetime
    items: list[OrderItemRecord] = field(default_factory=list)
    idempotency_key: str | None = None


class OrderRepository(Protocol):
    """Persistence interface for order history."""

    async def list_by_user(
        self,
        user_id: int,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[OrderRecord], int]:
        """Return (paginated orders newest-first with items, total count)."""
        ...

    async def get_by_idempotency_key(
        self,
        user_id: int,
        idempotency_key: str,
    ) -> OrderRecord | None:
        """Return an existing order for (user_id, idempotency_key) if present."""
        ...

    async def create_order(
        self,
        user_id: int,
        *,
        provider: str,
        provider_order_ref: str | None,
        idempotency_key: str | None = None,
        status: str,
        total: Decimal,
        items: list[tuple[str, int, Decimal]],
        placed_at: datetime | None = None,
    ) -> OrderRecord:
        """Create an order with items (used by order placement and tests)."""
        ...

    async def delete_by_user(self, user_id: int) -> None:
        """Delete all orders and items for user_id."""
        ...


def _to_order_record(row: object) -> OrderRecord:
    raw_items = getattr(row, "items", None) or []
    items = [
        OrderItemRecord(
            id=item.id,
            order_id=item.orderId,
            name=item.name,
            quantity=item.quantity,
            price=Decimal(str(item.price)),
        )
        for item in raw_items
    ]
    return OrderRecord(
        id=row.id,  # type: ignore[attr-defined]
        user_id=row.userId,  # type: ignore[attr-defined]
        provider=str(row.provider),  # type: ignore[attr-defined]
        provider_order_ref=row.providerOrderRef,  # type: ignore[attr-defined]
        idempotency_key=getattr(row, "idempotencyKey", None),
        status=str(row.status),  # type: ignore[attr-defined]
        total=Decimal(str(row.total)),  # type: ignore[attr-defined]
        placed_at=row.placedAt,  # type: ignore[attr-defined]
        items=items,
    )


class PrismaOrderRepository:
    """Prisma-backed order repository."""

    async def list_by_user(
        self,
        user_id: int,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[OrderRecord], int]:
        await ensure_db_connected()
        total = await db.order.count(where={"userId": user_id})
        rows = await db.order.find_many(
            where={"userId": user_id},
            include={"items": True},
            order=[{"placedAt": "desc"}, {"id": "desc"}],
            take=limit,
            skip=offset,
        )
        return [_to_order_record(r) for r in rows], total

    async def get_by_idempotency_key(
        self,
        user_id: int,
        idempotency_key: str,
    ) -> OrderRecord | None:
        await ensure_db_connected()
        row = await db.order.find_first(
            where={"userId": user_id, "idempotencyKey": idempotency_key},
            include={"items": True},
        )
        return _to_order_record(row) if row is not None else None

    async def create_order(
        self,
        user_id: int,
        *,
        provider: str,
        provider_order_ref: str | None,
        idempotency_key: str | None = None,
        status: str,
        total: Decimal,
        items: list[tuple[str, int, Decimal]],
        placed_at: datetime | None = None,
    ) -> OrderRecord:
        await ensure_db_connected()
        row = await db.order.create(
            data={
                "userId": user_id,
                "provider": provider,
                "providerOrderRef": provider_order_ref,
                **({"idempotencyKey": idempotency_key} if idempotency_key is not None else {}),
                "status": status,
                "total": total,
                **({"placedAt": placed_at} if placed_at is not None else {}),
                "items": {
                    "create": [
                        {"name": name, "quantity": qty, "price": price}
                        for name, qty, price in items
                    ]
                },
            },
            include={"items": True},
        )
        return _to_order_record(row)

    async def delete_by_user(self, user_id: int) -> None:
        await ensure_db_connected()
        orders = await db.order.find_many(where={"userId": user_id})
        order_ids = [o.id for o in orders]
        if order_ids:
            await db.orderitem.delete_many(where={"orderId": {"in": order_ids}})
        await db.order.delete_many(where={"userId": user_id})


class InMemoryOrderRepository:
    """In-memory order repository for unit tests."""

    def __init__(self) -> None:
        self._orders: dict[int, OrderRecord] = {}
        self._next_order_id = 1
        self._next_item_id = 1

    async def list_by_user(
        self,
        user_id: int,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[OrderRecord], int]:
        user_orders = [o for o in self._orders.values() if o.user_id == user_id]
        user_orders.sort(key=lambda o: (o.placed_at, o.id), reverse=True)
        total = len(user_orders)
        return user_orders[offset : offset + limit], total

    async def get_by_idempotency_key(
        self,
        user_id: int,
        idempotency_key: str,
    ) -> OrderRecord | None:
        for order in self._orders.values():
            if order.user_id == user_id and order.idempotency_key == idempotency_key:
                return order
        return None

    async def create_order(
        self,
        user_id: int,
        *,
        provider: str,
        provider_order_ref: str | None,
        idempotency_key: str | None = None,
        status: str,
        total: Decimal,
        items: list[tuple[str, int, Decimal]],
        placed_at: datetime | None = None,
    ) -> OrderRecord:
        oid = self._next_order_id
        self._next_order_id += 1
        item_records: list[OrderItemRecord] = []
        for name, qty, price in items:
            iid = self._next_item_id
            self._next_item_id += 1
            item_records.append(
                OrderItemRecord(
                    id=iid,
                    order_id=oid,
                    name=name,
                    quantity=qty,
                    price=price,
                )
            )
        rec = OrderRecord(
            id=oid,
            user_id=user_id,
            provider=provider,
            provider_order_ref=provider_order_ref,
            idempotency_key=idempotency_key,
            status=status,
            total=total,
            placed_at=placed_at or datetime.now(UTC),
            items=item_records,
        )
        self._orders[oid] = rec
        return rec

    async def delete_by_user(self, user_id: int) -> None:
        to_delete = [oid for oid, o in self._orders.items() if o.user_id == user_id]
        for oid in to_delete:
            del self._orders[oid]

    def reset(self) -> None:
        """Clear all stored orders."""
        self._orders.clear()
        self._next_order_id = 1
        self._next_item_id = 1


order_repo: OrderRepository = PrismaOrderRepository()


def set_order_repository(repo: OrderRepository) -> None:
    """Swap the active order repository (used by tests)."""
    global order_repo
    order_repo = repo


def get_order_repository() -> OrderRepository:
    """Return the active order repository."""
    return order_repo
