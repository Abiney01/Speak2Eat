"""User food preference repository."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Protocol

from app.db.session import db, ensure_db_connected

_UNSET = object()


def _enum_lower(value: object) -> str | None:
    if value is None:
        return None
    raw = value.value if isinstance(value, Enum) else str(value)
    return raw.lower()


@dataclass
class PreferenceRecord:
    """User food preference record."""

    user_id: int
    cuisines: list[str] = field(default_factory=list)
    spice_level: str | None = None
    diet: str | None = None
    allergies: list[str] = field(default_factory=list)
    budget_min_paise: int | None = None
    budget_max_paise: int | None = None
    dislikes: list[str] = field(default_factory=list)
    updated_at: datetime | None = None


class PreferenceRepository(Protocol):
    """Persistence interface for user food preferences."""

    async def get_by_user(self, user_id: int) -> PreferenceRecord | None:
        """Return preferences for user_id if present."""
        ...

    async def upsert_by_user(
        self,
        user_id: int,
        *,
        cuisines: list[str] | None | object = _UNSET,
        spice_level: str | None | object = _UNSET,
        diet: str | None | object = _UNSET,
        allergies: list[str] | None | object = _UNSET,
        budget_min_paise: int | None | object = _UNSET,
        budget_max_paise: int | None | object = _UNSET,
        dislikes: list[str] | None | object = _UNSET,
    ) -> PreferenceRecord:
        """Create or update preferences for user_id."""
        ...

    async def delete_by_user(self, user_id: int) -> None:
        """Delete preferences for user_id."""
        ...


def _to_preference_record(row: object) -> PreferenceRecord:
    raw_cuisines = getattr(row, "cuisines", None)
    raw_dislikes = getattr(row, "dislikes", None)
    raw_allergies = getattr(row, "allergies", None)
    return PreferenceRecord(
        user_id=row.userId,  # type: ignore[attr-defined]
        cuisines=list(raw_cuisines) if isinstance(raw_cuisines, list) else [],
        spice_level=_enum_lower(getattr(row, "spiceLevel", None)),
        diet=_enum_lower(getattr(row, "diet", None)),
        allergies=[a for a in (_enum_lower(x) for x in (raw_allergies or [])) if a is not None],
        budget_min_paise=getattr(row, "budgetMinPaise", None),
        budget_max_paise=getattr(row, "budgetMaxPaise", None),
        dislikes=list(raw_dislikes) if isinstance(raw_dislikes, list) else [],
        updated_at=getattr(row, "updatedAt", None),
    )


def _merge_field(incoming: object, existing_val: object, default: object) -> object:
    if incoming is not _UNSET:
        return incoming
    return existing_val if existing_val is not None else default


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
        cuisines: list[str] | None | object = _UNSET,
        spice_level: str | None | object = _UNSET,
        diet: str | None | object = _UNSET,
        allergies: list[str] | None | object = _UNSET,
        budget_min_paise: int | None | object = _UNSET,
        budget_max_paise: int | None | object = _UNSET,
        dislikes: list[str] | None | object = _UNSET,
    ) -> PreferenceRecord:
        await ensure_db_connected()
        existing = await self.get_by_user(user_id)

        merged_cuisines = list(_merge_field(cuisines, existing.cuisines if existing else None, []) or [])  # type: ignore[arg-type]
        merged_spice = _merge_field(spice_level, existing.spice_level if existing else None, None)
        merged_diet = _merge_field(diet, existing.diet if existing else None, None)
        merged_allergies = list(_merge_field(allergies, existing.allergies if existing else None, []) or [])  # type: ignore[arg-type]
        merged_min = _merge_field(budget_min_paise, existing.budget_min_paise if existing else None, None)
        merged_max = _merge_field(budget_max_paise, existing.budget_max_paise if existing else None, None)
        merged_dislikes = list(_merge_field(dislikes, existing.dislikes if existing else None, []) or [])  # type: ignore[arg-type]

        from prisma import Json

        payload = {
            "cuisines": Json(merged_cuisines),
            "spiceLevel": str(merged_spice).upper() if merged_spice is not None else None,
            "diet": str(merged_diet).upper() if merged_diet is not None else None,
            "allergies": [str(a).upper() for a in merged_allergies],
            "budgetMinPaise": merged_min,
            "budgetMaxPaise": merged_max,
            "dislikes": Json(merged_dislikes),
        }
        row = await db.preference.upsert(
            where={"userId": user_id},
            data={
                "create": {"userId": user_id, **payload},
                "update": payload,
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
        cuisines: list[str] | None | object = _UNSET,
        spice_level: str | None | object = _UNSET,
        diet: str | None | object = _UNSET,
        allergies: list[str] | None | object = _UNSET,
        budget_min_paise: int | None | object = _UNSET,
        budget_max_paise: int | None | object = _UNSET,
        dislikes: list[str] | None | object = _UNSET,
    ) -> PreferenceRecord:
        existing = self._items.get(user_id)
        merged_cuisines = list(_merge_field(cuisines, existing.cuisines if existing else None, []) or [])  # type: ignore[arg-type]
        merged_spice = _merge_field(spice_level, existing.spice_level if existing else None, None)
        merged_diet = _merge_field(diet, existing.diet if existing else None, None)
        merged_allergies = list(_merge_field(allergies, existing.allergies if existing else None, []) or [])  # type: ignore[arg-type]
        merged_min = _merge_field(budget_min_paise, existing.budget_min_paise if existing else None, None)
        merged_max = _merge_field(budget_max_paise, existing.budget_max_paise if existing else None, None)
        merged_dislikes = list(_merge_field(dislikes, existing.dislikes if existing else None, []) or [])  # type: ignore[arg-type]

        rec = PreferenceRecord(
            user_id=user_id,
            cuisines=merged_cuisines,
            spice_level=str(merged_spice) if merged_spice is not None else None,
            diet=str(merged_diet) if merged_diet is not None else None,
            allergies=[str(a) for a in merged_allergies],
            budget_min_paise=int(merged_min) if merged_min is not None else None,  # type: ignore[arg-type]
            budget_max_paise=int(merged_max) if merged_max is not None else None,  # type: ignore[arg-type]
            dislikes=merged_dislikes,
            updated_at=datetime.now(UTC),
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
