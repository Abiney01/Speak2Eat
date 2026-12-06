"""User delivery address repository."""

from dataclasses import dataclass
from datetime import UTC, datetime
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


address_repo: AddressRepository = PrismaAddressRepository()


def set_address_repository(repo: AddressRepository) -> None:
    """Swap the active address repository (used by tests)."""
    global address_repo
    address_repo = repo


def get_address_repository() -> AddressRepository:
    """Return the active address repository."""
    return address_repo
