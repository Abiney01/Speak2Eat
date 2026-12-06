"""Database repositories for user addresses, provider connections, and orders."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Protocol

from app.db.session import db, ensure_db_connected


@dataclass
class AddressRecord:
    """User delivery address record."""

    id: int
    user_id: int
    label: str
    line1: str
    line2: str | None
    city: str
    pincode: str
    is_default: bool
    created_at: datetime


@dataclass
class ProviderConnectionRecord:
    """Encrypted provider connection record."""

    id: int
    user_id: int
    provider: str
    encrypted_token: str
    expires_at: datetime | None
    status: str
    created_at: datetime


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


class AddressRepository(Protocol):
    """Persistence interface for user addresses."""

    async def list_by_user(self, user_id: int) -> list[AddressRecord]:
        """Return all addresses belonging to user_id."""
        ...

    async def get_by_id(self, address_id: int, user_id: int) -> AddressRecord | None:
        """Return an address if it exists and belongs to user_id."""
        ...

    async def create(
        self,
        user_id: int,
        *,
        label: str,
        line1: str,
        line2: str | None,
        city: str,
        pincode: str,
        is_default: bool,
    ) -> AddressRecord:
        """Create a new address for user_id."""
        ...

    async def clear_default(self, user_id: int) -> None:
        """Unset is_default on all addresses belonging to user_id."""
        ...

    async def update(
        self,
        address_id: int,
        user_id: int,
        *,
        updates: dict[str, object],
    ) -> AddressRecord | None:
        """Update fields on an address owned by user_id."""
        ...

    async def delete(self, address_id: int, user_id: int) -> bool:
        """Delete an address owned by user_id. Returns True if deleted."""
        ...

    async def delete_by_user(self, user_id: int) -> None:
        """Delete all addresses owned by user_id."""
        ...


class ProviderConnectionRepository(Protocol):
    """Persistence interface for provider connections."""

    async def list_by_user(self, user_id: int) -> list[ProviderConnectionRecord]:
        """List all provider connections for user_id."""
        ...

    async def upsert(
        self,
        user_id: int,
        *,
        provider: str,
        encrypted_token: str,
        status: str,
        expires_at: datetime | None = None,
    ) -> ProviderConnectionRecord:
        """Create or update a provider connection for (user_id, provider)."""
        ...

    async def delete(self, user_id: int, provider: str) -> bool:
        """Disconnect a provider for user_id. Returns True if removed."""
        ...

    async def delete_by_user(self, user_id: int) -> None:
        """Delete all provider connections for user_id."""
        ...


@dataclass
class PreferenceRecord:
    """User food preference record."""

    user_id: int
    cuisines: list[str] = field(default_factory=list)
    spice_level: str | None = None
    diet: str | None = None
    budget: int | None = None
    dislikes: list[str] = field(default_factory=list)


class PreferenceRepository(Protocol):
    """Persistence interface for user food preferences."""

    async def get_by_user(self, user_id: int) -> PreferenceRecord | None:
        """Return preferences for user_id if present."""
        ...

    async def upsert_by_user(
        self,
        user_id: int,
        *,
        cuisines: list[str] | None = None,
        spice_level: str | None = None,
        diet: str | None = None,
        budget: int | None = None,
        dislikes: list[str] | None = None,
    ) -> PreferenceRecord:
        """Create or update preferences for user_id."""
        ...

    async def delete_by_user(self, user_id: int) -> None:
        """Delete preferences for user_id."""
        ...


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


def _to_address_record(row: object) -> AddressRecord:
    return AddressRecord(
        id=row.id,  # type: ignore[attr-defined]
        user_id=row.userId,  # type: ignore[attr-defined]
        label=row.label,  # type: ignore[attr-defined]
        line1=row.line1,  # type: ignore[attr-defined]
        line2=row.line2,  # type: ignore[attr-defined]
        city=row.city,  # type: ignore[attr-defined]
        pincode=row.pincode,  # type: ignore[attr-defined]
        is_default=row.isDefault,  # type: ignore[attr-defined]
        created_at=row.createdAt,  # type: ignore[attr-defined]
    )


def _to_connection_record(row: object) -> ProviderConnectionRecord:
    return ProviderConnectionRecord(
        id=row.id,  # type: ignore[attr-defined]
        user_id=row.userId,  # type: ignore[attr-defined]
        provider=str(row.provider),  # type: ignore[attr-defined]
        encrypted_token=row.encryptedToken,  # type: ignore[attr-defined]
        expires_at=row.expiresAt,  # type: ignore[attr-defined]
        status=row.status,  # type: ignore[attr-defined]
        created_at=row.createdAt,  # type: ignore[attr-defined]
    )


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


class PrismaAddressRepository:
    """Prisma-backed address repository."""

    async def list_by_user(self, user_id: int) -> list[AddressRecord]:
        await ensure_db_connected()
        rows = await db.address.find_many(
            where={"userId": user_id},
            order=[{"isDefault": "desc"}, {"createdAt": "desc"}, {"id": "desc"}],
        )
        return [_to_address_record(r) for r in rows]

    async def get_by_id(self, address_id: int, user_id: int) -> AddressRecord | None:
        await ensure_db_connected()
        row = await db.address.find_first(where={"id": address_id, "userId": user_id})
        return _to_address_record(row) if row is not None else None

    async def create(
        self,
        user_id: int,
        *,
        label: str,
        line1: str,
        line2: str | None,
        city: str,
        pincode: str,
        is_default: bool,
    ) -> AddressRecord:
        await ensure_db_connected()
        row = await db.address.create(
            data={
                "userId": user_id,
                "label": label,
                "line1": line1,
                "line2": line2,
                "city": city,
                "pincode": pincode,
                "isDefault": is_default,
            }
        )
        return _to_address_record(row)

    async def clear_default(self, user_id: int) -> None:
        await ensure_db_connected()
        await db.address.update_many(
            where={"userId": user_id, "isDefault": True},
            data={"isDefault": False},
        )

    async def update(
        self,
        address_id: int,
        user_id: int,
        *,
        updates: dict[str, object],
    ) -> AddressRecord | None:
        await ensure_db_connected()
        existing = await self.get_by_id(address_id, user_id)
        if existing is None:
            return None
        field_map = {
            "label": "label",
            "line1": "line1",
            "line2": "line2",
            "city": "city",
            "pincode": "pincode",
            "is_default": "isDefault",
        }
        prisma_data = {field_map[k]: v for k, v in updates.items() if k in field_map}
        if not prisma_data:
            return existing
        row = await db.address.update(where={"id": address_id}, data=prisma_data)
        return _to_address_record(row) if row is not None else None

    async def delete(self, address_id: int, user_id: int) -> bool:
        await ensure_db_connected()
        count = await db.address.delete_many(where={"id": address_id, "userId": user_id})
        return count > 0

    async def delete_by_user(self, user_id: int) -> None:
        await ensure_db_connected()
        await db.address.delete_many(where={"userId": user_id})


class PrismaProviderConnectionRepository:
    """Prisma-backed provider connection repository."""

    async def list_by_user(self, user_id: int) -> list[ProviderConnectionRecord]:
        await ensure_db_connected()
        rows = await db.providerconnection.find_many(where={"userId": user_id})
        return [_to_connection_record(r) for r in rows]

    async def upsert(
        self,
        user_id: int,
        *,
        provider: str,
        encrypted_token: str,
        status: str,
        expires_at: datetime | None = None,
    ) -> ProviderConnectionRecord:
        await ensure_db_connected()
        row = await db.providerconnection.upsert(
            where={"userId_provider": {"userId": user_id, "provider": provider}},
            data={
                "create": {
                    "userId": user_id,
                    "provider": provider,
                    "encryptedToken": encrypted_token,
                    "status": status,
                    "expiresAt": expires_at,
                },
                "update": {
                    "encryptedToken": encrypted_token,
                    "status": status,
                    "expiresAt": expires_at,
                },
            },
        )
        return _to_connection_record(row)

    async def delete(self, user_id: int, provider: str) -> bool:
        await ensure_db_connected()
        count = await db.providerconnection.delete_many(
            where={"userId": user_id, "provider": provider}
        )
        return count > 0

    async def delete_by_user(self, user_id: int) -> None:
        await ensure_db_connected()
        await db.providerconnection.delete_many(where={"userId": user_id})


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


class InMemoryAddressRepository:
    """In-memory address repository for unit tests."""

    def __init__(self) -> None:
        self._items: dict[int, AddressRecord] = {}
        self._next_id = 1

    async def list_by_user(self, user_id: int) -> list[AddressRecord]:
        rows = [r for r in self._items.values() if r.user_id == user_id]
        return sorted(
            rows,
            key=lambda r: (r.is_default, r.created_at, r.id),
            reverse=True,
        )

    async def get_by_id(self, address_id: int, user_id: int) -> AddressRecord | None:
        rec = self._items.get(address_id)
        if rec is None or rec.user_id != user_id:
            return None
        return rec

    async def create(
        self,
        user_id: int,
        *,
        label: str,
        line1: str,
        line2: str | None,
        city: str,
        pincode: str,
        is_default: bool,
    ) -> AddressRecord:
        aid = self._next_id
        self._next_id += 1
        rec = AddressRecord(
            id=aid,
            user_id=user_id,
            label=label,
            line1=line1,
            line2=line2,
            city=city,
            pincode=pincode,
            is_default=is_default,
            created_at=datetime.now(UTC),
        )
        self._items[aid] = rec
        return rec

    async def clear_default(self, user_id: int) -> None:
        for rec in self._items.values():
            if rec.user_id == user_id and rec.is_default:
                rec.is_default = False

    async def update(
        self,
        address_id: int,
        user_id: int,
        *,
        updates: dict[str, object],
    ) -> AddressRecord | None:
        rec = await self.get_by_id(address_id, user_id)
        if rec is None:
            return None
        for key, value in updates.items():
            if hasattr(rec, key):
                setattr(rec, key, value)
        return rec

    async def delete(self, address_id: int, user_id: int) -> bool:
        rec = await self.get_by_id(address_id, user_id)
        if rec is None:
            return False
        del self._items[address_id]
        return True

    async def delete_by_user(self, user_id: int) -> None:
        to_delete = [aid for aid, rec in self._items.items() if rec.user_id == user_id]
        for aid in to_delete:
            del self._items[aid]

    def reset(self) -> None:
        """Clear all stored addresses."""
        self._items.clear()
        self._next_id = 1


class InMemoryProviderConnectionRepository:
    """In-memory provider connection repository for unit tests."""

    def __init__(self) -> None:
        self._items: dict[tuple[int, str], ProviderConnectionRecord] = {}
        self._next_id = 1

    async def list_by_user(self, user_id: int) -> list[ProviderConnectionRecord]:
        return [rec for (uid, _), rec in self._items.items() if uid == user_id]

    async def upsert(
        self,
        user_id: int,
        *,
        provider: str,
        encrypted_token: str,
        status: str,
        expires_at: datetime | None = None,
    ) -> ProviderConnectionRecord:
        key = (user_id, provider)
        existing = self._items.get(key)
        if existing is not None:
            existing.encrypted_token = encrypted_token
            existing.status = status
            existing.expires_at = expires_at
            return existing
        cid = self._next_id
        self._next_id += 1
        rec = ProviderConnectionRecord(
            id=cid,
            user_id=user_id,
            provider=provider,
            encrypted_token=encrypted_token,
            expires_at=expires_at,
            status=status,
            created_at=datetime.now(UTC),
        )
        self._items[key] = rec
        return rec

    async def delete(self, user_id: int, provider: str) -> bool:
        return self._items.pop((user_id, provider), None) is not None

    async def delete_by_user(self, user_id: int) -> None:
        to_delete = [key for key in self._items if key[0] == user_id]
        for key in to_delete:
            del self._items[key]

    def reset(self) -> None:
        """Clear all stored connections."""
        self._items.clear()
        self._next_id = 1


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


def _to_preference_record(row: object) -> PreferenceRecord:
    raw_cuisines = getattr(row, "cuisines", None)
    raw_dislikes = getattr(row, "dislikes", None)
    return PreferenceRecord(
        user_id=row.userId,  # type: ignore[attr-defined]
        cuisines=list(raw_cuisines) if isinstance(raw_cuisines, list) else [],
        spice_level=getattr(row, "spiceLevel", None),
        diet=getattr(row, "diet", None),
        budget=getattr(row, "budget", None),
        dislikes=list(raw_dislikes) if isinstance(raw_dislikes, list) else [],
    )


class PrismaPreferenceRepository:
    """Prisma-backed user preference repository."""

    async def get_by_user(self, user_id: int) -> PreferenceRecord | None:
        await ensure_db_connected()
        row = await db.preference.find_unique(where={"userId": user_id})
        return _to_preference_record(row) if row is not None else None

    async def upsert_by_user(
        self,
        user_id: int,
        *,
        cuisines: list[str] | None = None,
        spice_level: str | None = None,
        diet: str | None = None,
        budget: int | None = None,
        dislikes: list[str] | None = None,
    ) -> PreferenceRecord:
        await ensure_db_connected()
        existing = await self.get_by_user(user_id)
        merged_cuisines = cuisines if cuisines is not None else (existing.cuisines if existing else [])
        merged_spice = spice_level if spice_level is not None else (existing.spice_level if existing else None)
        merged_diet = diet if diet is not None else (existing.diet if existing else None)
        merged_budget = budget if budget is not None else (existing.budget if existing else None)
        merged_dislikes = dislikes if dislikes is not None else (existing.dislikes if existing else [])

        from prisma import Json

        row = await db.preference.upsert(
            where={"userId": user_id},
            data={
                "create": {
                    "userId": user_id,
                    "cuisines": Json(merged_cuisines),
                    "spiceLevel": merged_spice,
                    "diet": merged_diet,
                    "budget": merged_budget,
                    "dislikes": Json(merged_dislikes),
                },
                "update": {
                    "cuisines": Json(merged_cuisines),
                    "spiceLevel": merged_spice,
                    "diet": merged_diet,
                    "budget": merged_budget,
                    "dislikes": Json(merged_dislikes),
                },
            },
        )
        return _to_preference_record(row)

    async def delete_by_user(self, user_id: int) -> None:
        await ensure_db_connected()
        await db.preference.delete_many(where={"userId": user_id})


class InMemoryPreferenceRepository:
    """In-memory preference repository for unit tests."""

    def __init__(self) -> None:
        self._items: dict[int, PreferenceRecord] = {}

    async def get_by_user(self, user_id: int) -> PreferenceRecord | None:
        return self._items.get(user_id)

    async def upsert_by_user(
        self,
        user_id: int,
        *,
        cuisines: list[str] | None = None,
        spice_level: str | None = None,
        diet: str | None = None,
        budget: int | None = None,
        dislikes: list[str] | None = None,
    ) -> PreferenceRecord:
        existing = self._items.get(user_id)
        rec = PreferenceRecord(
            user_id=user_id,
            cuisines=list(cuisines) if cuisines is not None else (list(existing.cuisines) if existing else []),
            spice_level=spice_level if spice_level is not None else (existing.spice_level if existing else None),
            diet=diet if diet is not None else (existing.diet if existing else None),
            budget=budget if budget is not None else (existing.budget if existing else None),
            dislikes=list(dislikes) if dislikes is not None else (list(existing.dislikes) if existing else []),
        )
        self._items[user_id] = rec
        return rec

    async def delete_by_user(self, user_id: int) -> None:
        self._items.pop(user_id, None)

    def reset(self) -> None:
        """Clear all stored preferences."""
        self._items.clear()


address_repo: AddressRepository = PrismaAddressRepository()
provider_connection_repo: ProviderConnectionRepository = PrismaProviderConnectionRepository()
order_repo: OrderRepository = PrismaOrderRepository()
preference_repo: PreferenceRepository = PrismaPreferenceRepository()


def set_preference_repository(repo: PreferenceRepository) -> None:
    """Swap the active preference repository (used by tests)."""
    global preference_repo
    preference_repo = repo


def get_preference_repository() -> PreferenceRepository:
    """Return the active preference repository."""
    return preference_repo


def set_address_repository(repo: AddressRepository) -> None:
    """Swap the active address repository (used by tests)."""
    global address_repo
    address_repo = repo


def get_address_repository() -> AddressRepository:
    """Return the active address repository."""
    return address_repo


def set_provider_connection_repository(repo: ProviderConnectionRepository) -> None:
    """Swap the active provider connection repository (used by tests)."""
    global provider_connection_repo
    provider_connection_repo = repo


def get_provider_connection_repository() -> ProviderConnectionRepository:
    """Return the active provider connection repository."""
    return provider_connection_repo


def set_order_repository(repo: OrderRepository) -> None:
    """Swap the active order repository (used by tests)."""
    global order_repo
    order_repo = repo


def get_order_repository() -> OrderRepository:
    """Return the active order repository."""
    return order_repo
