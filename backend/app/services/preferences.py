"""Preference service and structured taste validation."""

import re
from enum import StrEnum

from app.db.repositories.preferences import (
    _UNSET,
    PreferenceRecord,
    get_preference_repository,
)
from app.services.header_insight import invalidate_header_insight_cache

MAX_CUISINES = 5
MAX_DISLIKES = 8
MAX_DISLIKE_LEN = 30
MAX_ALLERGIES = 11
MAX_BUDGET_PAISE = 5_000_000

ALLOWED_CUISINES = frozenset(
    {
        "south indian",
        "north indian",
        "hyderabadi",
        "chettinad",
        "mughlai",
        "chinese",
        "continental",
        "street food",
        "bakery",
        "beverages",
    }
)

DISLIKE_RE = re.compile(r"^[a-z0-9][a-z0-9\s-]{0,29}$")


class DietType(StrEnum):
    """Supported diet enums."""

    VEG = "veg"
    NON_VEG = "non_veg"
    EGGETARIAN = "eggetarian"
    VEGAN = "vegan"
    JAIN = "jain"


class SpiceLevel(StrEnum):
    """Supported spice level enums."""

    MILD = "mild"
    MEDIUM = "medium"
    SPICY = "spicy"
    EXTRA_SPICY = "extra_spicy"


class AllergyType(StrEnum):
    """Supported allergen enums."""

    PEANUTS = "peanuts"
    TREE_NUTS = "tree_nuts"
    DAIRY = "dairy"
    EGGS = "eggs"
    GLUTEN = "gluten"
    SOY = "soy"
    FISH = "fish"
    SHELLFISH = "shellfish"
    SESAME = "sesame"
    MUSTARD = "mustard"
    SULFITES = "sulfites"


class MoodTagType(StrEnum):
    """Supported structured mood tag enums."""

    COMFORT = "comfort"
    LIGHT = "light"
    SPICY_CRAVING = "spicy_craving"
    CELEBRATE = "celebrate"
    QUICK = "quick"
    HEALTHY = "healthy"


async def get_user_preferences(user_id: int) -> PreferenceRecord:
    """Return saved preferences for user_id, or an empty record if none exist."""
    repo = get_preference_repository()
    existing = await repo.get_by_user(user_id)
    if existing is not None:
        return existing
    return PreferenceRecord(user_id=user_id)


async def upsert_user_preferences(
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
    repo = get_preference_repository()
    record = await repo.upsert_by_user(
        user_id,
        cuisines=cuisines,
        spice_level=spice_level,
        diet=diet,
        allergies=allergies,
        budget_min_paise=budget_min_paise,
        budget_max_paise=budget_max_paise,
        dislikes=dislikes,
    )
    invalidate_header_insight_cache(user_id)
    return record


async def delete_user_preferences(user_id: int) -> None:
    """Delete preferences for user_id."""
    await get_preference_repository().delete_by_user(user_id)
    invalidate_header_insight_cache(user_id)
