"""User preferences routes (public authenticated + internal agent)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field

from app.api.auth import AuthenticatedUser, get_current_user
from app.api.livekit import _verify_agent_secret
from app.db.account_repositories import PreferenceRecord
from app.services.preferences import get_user_preferences, upsert_user_preferences

router = APIRouter(prefix="/api/preferences", tags=["preferences"])
internal_router = APIRouter(prefix="/api/internal/preferences", tags=["internal"])


class PreferenceResponse(BaseModel):
    """User food preference payload."""

    user_id: int
    cuisines: list[str]
    spice_level: str | None
    diet: str | None
    budget: int | None
    dislikes: list[str]


class PreferenceUpdateRequest(BaseModel):
    """Partial update payload for user food preferences."""

    cuisines: list[str] | None = Field(default=None, max_length=5)
    spice_level: str | None = Field(default=None, max_length=32)
    diet: str | None = Field(default=None, max_length=64)
    budget: int | None = Field(default=None, ge=0, le=50000)
    dislikes: list[str] | None = Field(default=None, max_length=8)


def _serialize_preferences(pref: PreferenceRecord) -> PreferenceResponse:
    return PreferenceResponse(
        user_id=pref.user_id,
        cuisines=pref.cuisines,
        spice_level=pref.spice_level,
        diet=pref.diet,
        budget=pref.budget,
        dislikes=pref.dislikes,
    )


@router.get("", response_model=PreferenceResponse)
async def get_my_preferences(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> PreferenceResponse:
    """Return the authenticated user's saved food preferences."""
    pref = await get_user_preferences(user.numeric_user_id)
    return _serialize_preferences(pref)


@router.put("", response_model=PreferenceResponse)
async def update_my_preferences(
    body: PreferenceUpdateRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> PreferenceResponse:
    """Update the authenticated user's saved food preferences."""
    pref = await upsert_user_preferences(
        user.numeric_user_id,
        cuisines=body.cuisines,
        spice_level=body.spice_level,
        diet=body.diet,
        budget=body.budget,
        dislikes=body.dislikes,
    )
    return _serialize_preferences(pref)


@internal_router.get("/{user_id}", response_model=PreferenceResponse)
async def get_user_preferences_internal(
    user_id: int,
    x_agent_secret: Annotated[str | None, Header()] = None,
) -> PreferenceResponse:
    """Fetch user preferences for the voice agent (X-Agent-Secret required)."""
    _verify_agent_secret(x_agent_secret)
    pref = await get_user_preferences(user_id)
    return _serialize_preferences(pref)


@internal_router.put("/{user_id}", response_model=PreferenceResponse)
async def update_user_preferences_internal(
    user_id: int,
    body: PreferenceUpdateRequest,
    x_agent_secret: Annotated[str | None, Header()] = None,
) -> PreferenceResponse:
    """Update user preferences from the voice agent (X-Agent-Secret required)."""
    _verify_agent_secret(x_agent_secret)
    pref = await upsert_user_preferences(
        user_id,
        cuisines=body.cuisines,
        spice_level=body.spice_level,
        diet=body.diet,
        budget=body.budget,
        dislikes=body.dislikes,
    )
    return _serialize_preferences(pref)
