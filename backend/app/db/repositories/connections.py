"""Encrypted provider connection repository."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from app.db.session import db, ensure_db_connected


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


provider_connection_repo: ProviderConnectionRepository = PrismaProviderConnectionRepository()


def set_provider_connection_repository(repo: ProviderConnectionRepository) -> None:
    """Swap the active provider connection repository (used by tests)."""
    global provider_connection_repo
    provider_connection_repo = repo


def get_provider_connection_repository() -> ProviderConnectionRepository:
    """Return the active provider connection repository."""
    return provider_connection_repo
