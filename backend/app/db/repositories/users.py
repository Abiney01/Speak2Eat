"""Database repositories for user accounts and auth state."""

from dataclasses import dataclass
from typing import Protocol

from prisma.errors import UniqueViolationError

from app.db.session import db, ensure_db_connected


@dataclass
class UserRecord:
    """Minimal user account record."""

    id: int
    email: str
    password_hash: str
    session_version: int
    name: str | None = None
    phone: str | None = None


class DuplicateEmailError(Exception):
    """Raised when registering an email that already exists."""


class UserRepository(Protocol):
    """Persistence interface for user accounts."""

    async def get_by_email(self, email: str) -> UserRecord | None:
        """Fetch a user by normalized lowercase email."""
        ...

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Fetch a user by numeric id."""
        ...

    async def create_user(self, email: str, password_hash: str) -> UserRecord:
        """Create a new user or raise DuplicateEmailError."""
        ...

    async def update_password_hash(self, user_id: int, password_hash: str) -> None:
        """Persist a rehashed password for user_id."""
        ...

    async def bump_session_version(self, user_id: int) -> int:
        """Increment session_version to invalidate existing session cookies."""
        ...

    async def update_profile(
        self,
        user_id: int,
        *,
        name: str | None,
        phone: str | None,
        update_name: bool = False,
        update_phone: bool = False,
    ) -> UserRecord | None:
        """Update optional profile fields for user_id."""
        ...

    async def delete_user_data(self, user_id: int) -> None:
        """Delete the user and all associated rows across all user-owned tables."""
        ...


class PrismaUserRepository:
    """Prisma-backed user repository."""

    async def get_by_email(self, email: str) -> UserRecord | None:
        await ensure_db_connected()
        row = await db.user.find_unique(where={"email": email})
        if row is None:
            return None
        return UserRecord(
            id=row.id,
            email=row.email,
            password_hash=row.passwordHash,
            session_version=row.sessionVersion,
            name=row.name,
            phone=row.phone,
        )

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        await ensure_db_connected()
        row = await db.user.find_unique(where={"id": user_id})
        if row is None:
            return None
        return UserRecord(
            id=row.id,
            email=row.email,
            password_hash=row.passwordHash,
            session_version=row.sessionVersion,
            name=row.name,
            phone=row.phone,
        )

    async def create_user(self, email: str, password_hash: str) -> UserRecord:
        await ensure_db_connected()
        try:
            row = await db.user.create(
                data={
                    "email": email,
                    "passwordHash": password_hash,
                    "sessionVersion": 1,
                }
            )
        except UniqueViolationError as exc:
            raise DuplicateEmailError from exc
        return UserRecord(
            id=row.id,
            email=row.email,
            password_hash=row.passwordHash,
            session_version=row.sessionVersion,
        )

    async def update_password_hash(self, user_id: int, password_hash: str) -> None:
        await ensure_db_connected()
        await db.user.update(
            where={"id": user_id},
            data={"passwordHash": password_hash},
        )

    async def bump_session_version(self, user_id: int) -> int:
        await ensure_db_connected()
        row = await db.user.update(
            where={"id": user_id},
            data={"sessionVersion": {"increment": 1}},
        )
        return row.sessionVersion if row is not None else 0

    async def update_profile(
        self,
        user_id: int,
        *,
        name: str | None,
        phone: str | None,
        update_name: bool = False,
        update_phone: bool = False,
    ) -> UserRecord | None:
        await ensure_db_connected()
        data: dict[str, str | None] = {}
        if update_name:
            data["name"] = name
        if update_phone:
            data["phone"] = phone
        if not data:
            return await self.get_by_id(user_id)
        row = await db.user.update(where={"id": user_id}, data=data)
        if row is None:
            return None
        return UserRecord(
            id=row.id,
            email=row.email,
            password_hash=row.passwordHash,
            session_version=row.sessionVersion,
            name=row.name,
            phone=row.phone,
        )

    async def delete_user_data(self, user_id: int) -> None:
        await ensure_db_connected()
        orders = await db.order.find_many(where={"userId": user_id})
        order_ids = [o.id for o in orders]
        if order_ids:
            await db.orderitem.delete_many(where={"orderId": {"in": order_ids}})
        await db.order.delete_many(where={"userId": user_id})
        await db.address.delete_many(where={"userId": user_id})
        await db.preference.delete_many(where={"userId": user_id})
        await db.providerconnection.delete_many(where={"userId": user_id})
        await db.dishembedding.delete_many(where={"userId": user_id})
        await db.user.delete_many(where={"id": user_id})


class InMemoryUserRepository:
    """In-memory user repository for unit tests."""

    def __init__(self) -> None:
        self._users_by_id: dict[int, UserRecord] = {}
        self._id_by_email: dict[str, int] = {}
        self._next_id = 1

    async def get_by_email(self, email: str) -> UserRecord | None:
        uid = self._id_by_email.get(email)
        return self._users_by_id.get(uid) if uid is not None else None

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        return self._users_by_id.get(user_id)

    async def create_user(self, email: str, password_hash: str) -> UserRecord:
        if email in self._id_by_email:
            raise DuplicateEmailError
        uid = self._next_id
        self._next_id += 1
        rec = UserRecord(
            id=uid,
            email=email,
            password_hash=password_hash,
            session_version=1,
        )
        self._users_by_id[uid] = rec
        self._id_by_email[email] = uid
        return rec

    async def update_password_hash(self, user_id: int, password_hash: str) -> None:
        rec = self._users_by_id.get(user_id)
        if rec is not None:
            rec.password_hash = password_hash

    async def bump_session_version(self, user_id: int) -> int:
        rec = self._users_by_id.get(user_id)
        if rec is None:
            return 0
        rec.session_version += 1
        return rec.session_version

    async def update_profile(
        self,
        user_id: int,
        *,
        name: str | None,
        phone: str | None,
        update_name: bool = False,
        update_phone: bool = False,
    ) -> UserRecord | None:
        rec = self._users_by_id.get(user_id)
        if rec is None:
            return None
        if update_name:
            rec.name = name
        if update_phone:
            rec.phone = phone
        return rec

    async def delete_user_data(self, user_id: int) -> None:
        rec = self._users_by_id.pop(user_id, None)
        if rec is not None:
            self._id_by_email.pop(rec.email, None)

    def reset(self) -> None:
        """Clear all stored users."""
        self._users_by_id.clear()
        self._id_by_email.clear()
        self._next_id = 1


user_repo: UserRepository = PrismaUserRepository()


def set_user_repository(repo: UserRepository) -> None:
    """Swap the active user repository (used by tests)."""
    global user_repo
    user_repo = repo


def get_user_repository() -> UserRepository:
    """Return the active user repository."""
    return user_repo
