"""Preference service."""

from app.db.account_repositories import PreferenceRecord, get_preference_repository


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
    cuisines: list[str] | None = None,
    spice_level: str | None = None,
    diet: str | None = None,
    budget: int | None = None,
    dislikes: list[str] | None = None,
) -> PreferenceRecord:
    """Create or update preferences for user_id."""
    repo = get_preference_repository()
    return await repo.upsert_by_user(
        user_id,
        cuisines=cuisines,
        spice_level=spice_level,
        diet=diet,
        budget=budget,
        dislikes=dislikes,
    )
