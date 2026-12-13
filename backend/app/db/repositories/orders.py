"""Order history repository.

Note: `orders.total` and `order_items.price` are deprecated nullable columns
retained temporarily for data verification and must never be read or written.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Protocol

from prisma.errors import ForeignKeyViolationError, UniqueViolationError

from app.db.session import db, ensure_db_connected


class DuplicateIdempotencyKeyError(Exception):
    """Raised when (user_id, idempotency_key) already exists in orders."""


class InvalidOrderUserError(Exception):
    """Raised when user_id violates the orders.user_id foreign key."""


def _enum_str(value: object) -> str:
    """Normalize Prisma enum or string to its string value."""
    return str(value.value) if isinstance(value, Enum) else str(value)


@dataclass
class OrderItemRecord:
    """Line item belonging to an order."""

    id: int
    order_id: int
    item_id: str
    name: str
    quantity: int
    price_paise: int


@dataclass
class OrderRecord:
    """Order history record."""

    id: int
    user_id: int
    provider: str
    provider_order_ref: str | None
    idempotency_key: str
    status: str
    total_paise: int
    restaurant_id: str
    restaurant_name: str
    placed_at: datetime
    mood_tags: list[str] = field(default_factory=list)
    items: list[OrderItemRecord] = field(default_factory=list)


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

    async def list_by_user_cursor(
        self,
        user_id: int,
        *,
        limit: int,
        cursor: tuple[datetime, int] | None = None,
    ) -> tuple[list[OrderRecord], bool]:
        """Return (orders newest-first up to limit, has_more) using (placed_at, id) keyset."""
        ...

    async def get_by_id_for_user(self, user_id: int, order_id: int) -> OrderRecord | None:
        """Return an order if owned by user_id, else None."""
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
        idempotency_key: str,
        status: str,
        total_paise: int,
        restaurant_id: str,
        restaurant_name: str,
        items: list[tuple[str, str, int, int]],
        placed_at: datetime | None = None,
        mood_tags: list[str] | None = None,
    ) -> OrderRecord:
        """Create an order with items (item_id, name, quantity, price_paise)."""
        ...

    async def clear_mood_tags_by_user(self, user_id: int) -> None:
        """Clear mood_tags on all orders for user_id without deleting orders."""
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
            item_id=item.itemId,
            name=item.name,
            quantity=item.quantity,
            price_paise=int(item.pricePaise),
        )
        for item in raw_items
    ]
    raw_mood_tags = getattr(row, "moodTags", None) or []
    mood_tags = [_enum_str(tag).lower() for tag in raw_mood_tags]
    return OrderRecord(
        id=row.id,  # type: ignore[attr-defined]
        user_id=row.userId,  # type: ignore[attr-defined]
        provider=_enum_str(row.provider),  # type: ignore[attr-defined]
        provider_order_ref=row.providerOrderRef,  # type: ignore[attr-defined]
        idempotency_key=row.idempotencyKey,  # type: ignore[attr-defined]
        status=_enum_str(row.status),  # type: ignore[attr-defined]
        total_paise=int(row.totalPaise),  # type: ignore[attr-defined]
        restaurant_id=row.restaurantId,  # type: ignore[attr-defined]
        restaurant_name=row.restaurantName,  # type: ignore[attr-defined]
        placed_at=row.placedAt,  # type: ignore[attr-defined]
        mood_tags=mood_tags,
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
            include={"items": {"order_by": {"id": "asc"}}},
            order=[{"placedAt": "desc"}, {"id": "desc"}],
            take=limit,
            skip=offset,
        )
        return [_to_order_record(r) for r in rows], total

    async def list_by_user_cursor(
        self,
        user_id: int,
        *,
        limit: int,
        cursor: tuple[datetime, int] | None = None,
    ) -> tuple[list[OrderRecord], bool]:
        await ensure_db_connected()
        where: dict[str, object] = {"userId": user_id}
        if cursor is not None:
            c_placed_at, c_id = cursor
            where["OR"] = [
                {"placedAt": {"lt": c_placed_at}},
                {"placedAt": c_placed_at, "id": {"lt": c_id}},
            ]
        rows = await db.order.find_many(
            where=where,
            include={"items": {"order_by": {"id": "asc"}}},
            order=[{"placedAt": "desc"}, {"id": "desc"}],
            take=limit + 1,
        )
        has_more = len(rows) > limit
        return [_to_order_record(r) for r in rows[:limit]], has_more

    async def get_by_id_for_user(self, user_id: int, order_id: int) -> OrderRecord | None:
        await ensure_db_connected()
        row = await db.order.find_first(
            where={"id": order_id, "userId": user_id},
            include={"items": {"order_by": {"id": "asc"}}},
        )
        return _to_order_record(row) if row is not None else None

    async def get_by_idempotency_key(
        self,
        user_id: int,
        idempotency_key: str,
    ) -> OrderRecord | None:
        await ensure_db_connected()
        row = await db.order.find_first(
            where={"userId": user_id, "idempotencyKey": idempotency_key},
            include={"items": {"order_by": {"id": "asc"}}},
        )
        return _to_order_record(row) if row is not None else None

    async def create_order(
        self,
        user_id: int,
        *,
        provider: str,
        provider_order_ref: str | None,
        idempotency_key: str,
        status: str,
        total_paise: int,
        restaurant_id: str,
        restaurant_name: str,
        items: list[tuple[str, str, int, int]],
        placed_at: datetime | None = None,
        mood_tags: list[str] | None = None,
    ) -> OrderRecord:
        await ensure_db_connected()
        normalized_tags = [tag.upper() for tag in mood_tags] if mood_tags else []
        try:
            async with db.tx() as tx:
                row = await tx.order.create(
                    data={
                        "userId": user_id,
                        "provider": provider,
                        "providerOrderRef": provider_order_ref,
                        "idempotencyKey": idempotency_key,
                        "status": status,
                        "totalPaise": total_paise,
                        "restaurantId": restaurant_id,
                        "restaurantName": restaurant_name,
                        **({"moodTags": normalized_tags} if normalized_tags else {}),
                        **({"placedAt": placed_at} if placed_at is not None else {}),
                        "items": {
                            "create": [
                                {
                                    "itemId": item_id,
                                    "name": name,
                                    "quantity": qty,
                                    "pricePaise": price_paise,
                                }
                                for item_id, name, qty, price_paise in items
                            ]
                        },
                    },
                    include={"items": {"order_by": {"id": "asc"}}},
                )
        except UniqueViolationError as exc:
            raise DuplicateIdempotencyKeyError from exc
        except ForeignKeyViolationError as exc:
            raise InvalidOrderUserError from exc
        return _to_order_record(row)

    async def clear_mood_tags_by_user(self, user_id: int) -> None:
        await ensure_db_connected()
        await db.order.update_many(
            where={"userId": user_id},
            data={"moodTags": []},
        )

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

    async def list_by_user_cursor(
        self,
        user_id: int,
        *,
        limit: int,
        cursor: tuple[datetime, int] | None = None,
    ) -> tuple[list[OrderRecord], bool]:
        user_orders = [o for o in self._orders.values() if o.user_id == user_id]
        if cursor is not None:
            c_placed_at, c_id = cursor
            user_orders = [
                o
                for o in user_orders
                if (o.placed_at.astimezone(UTC), o.id) < (c_placed_at.astimezone(UTC), c_id)
            ]
        user_orders.sort(key=lambda o: (o.placed_at.astimezone(UTC), o.id), reverse=True)
        has_more = len(user_orders) > limit
        return user_orders[:limit], has_more

    async def get_by_id_for_user(self, user_id: int, order_id: int) -> OrderRecord | None:
        order = self._orders.get(order_id)
        if order is None or order.user_id != user_id:
            return None
        return order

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
        idempotency_key: str,
        status: str,
        total_paise: int,
        restaurant_id: str,
        restaurant_name: str,
        items: list[tuple[str, str, int, int]],
        placed_at: datetime | None = None,
        mood_tags: list[str] | None = None,
    ) -> OrderRecord:
        if await self.get_by_idempotency_key(user_id, idempotency_key) is not None:
            raise DuplicateIdempotencyKeyError
        oid = self._next_order_id
        self._next_order_id += 1
        item_records: list[OrderItemRecord] = []
        for item_id, name, qty, price_paise in items:
            iid = self._next_item_id
            self._next_item_id += 1
            item_records.append(
                OrderItemRecord(
                    id=iid,
                    order_id=oid,
                    item_id=item_id,
                    name=name,
                    quantity=qty,
                    price_paise=price_paise,
                )
            )
        rec = OrderRecord(
            id=oid,
            user_id=user_id,
            provider=provider,
            provider_order_ref=provider_order_ref,
            idempotency_key=idempotency_key,
            status=status,
            total_paise=total_paise,
            restaurant_id=restaurant_id,
            restaurant_name=restaurant_name,
            placed_at=placed_at or datetime.now(UTC),
            mood_tags=[tag.lower() for tag in mood_tags] if mood_tags else [],
            items=item_records,
        )
        self._orders[oid] = rec
        return rec

    async def clear_mood_tags_by_user(self, user_id: int) -> None:
        for order in self._orders.values():
            if order.user_id == user_id:
                order.mood_tags = []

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
