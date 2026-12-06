"""User food preference repository."""

from dataclasses import dataclass, field
from typing import Protocol

from app.db.session import db, ensure_db_connected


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


preference_repo: PreferenceRepository = PrismaPreferenceRepository()


def set_preference_repository(repo: PreferenceRepository) -> None:
    """Swap the active preference repository (used by tests)."""
    global preference_repo
    preference_repo = repo


def get_preference_repository() -> PreferenceRepository:
    """Return the active preference repository."""
    return preference_repo
