"""User preferences routes (public authenticated + internal agent)."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.api.auth import AuthenticatedUser, get_current_user
from app.api.internal_auth import verify_agent_secret
from app.db.account_repositories import (
    FavoriteDishRecord,
    FavoriteRestaurantRecord,
    MoodDishStatRecord,
    PreferenceRecord,
)
from app.db.repositories.preferences import _UNSET
from app.security import require_csrf_protection
from app.services.favorites import (
    VerifiedOrderNotFoundError,
    derive_favorites_from_verified_order,
    get_compact_agent_profile,
)
from app.services.preferences import (
    ALLOWED_CUISINES,
    DISLIKE_RE,
    MAX_ALLERGIES,
    MAX_BUDGET_PAISE,
    MAX_CUISINES,
    MAX_DISLIKE_LEN,
    MAX_DISLIKES,
    AllergyType,
    DietType,
    SpiceLevel,
    get_user_preferences,
    upsert_user_preferences,
)
from app.services.validation import strip_control_chars

router = APIRouter(prefix="/api/preferences", tags=["preferences"])
internal_router = APIRouter(prefix="/api/internal", tags=["internal"])


def _normalize_enum_str(value: object) -> object:
    if isinstance(value, str):
        cleaned = strip_control_chars(value).strip().lower()
        if cleaned == "non-veg":
            return "non_veg"
        return cleaned
    return value


class PreferenceResponse(BaseModel):
    """User food preference payload."""

    user_id: int
    cuisines: list[str]
    spice_level: SpiceLevel | None
    diet: DietType | None
    allergies: list[AllergyType]
    budget_min_paise: int | None
    budget_max_paise: int | None
    dislikes: list[str]
    updated_at: datetime | None = None


class PreferenceUpdateRequest(BaseModel):
    """Validated structured update payload for user food preferences."""

    model_config = ConfigDict(extra="forbid")

    cuisines: list[str] | None = Field(default=None, max_length=MAX_CUISINES)
    spice_level: SpiceLevel | None = None
    diet: DietType | None = None
    allergies: list[AllergyType] | None = Field(default=None, max_length=MAX_ALLERGIES)
    budget_min_paise: int | None = Field(default=None, ge=0, le=MAX_BUDGET_PAISE)
    budget_max_paise: int | None = Field(default=None, ge=0, le=MAX_BUDGET_PAISE)
    dislikes: list[str] | None = Field(default=None, max_length=MAX_DISLIKES)

    @field_validator("diet", "spice_level", mode="before")
    @classmethod
    def _clean_enum_scalar(cls, value: object) -> object:
        if value is None:
            return None
        return _normalize_enum_str(value)

    @field_validator("allergies", mode="before")
    @classmethod
    def _clean_allergies(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, list):
            return value
        seen: list[object] = []
        for item in value:
            norm = _normalize_enum_str(item)
            if norm not in seen:
                seen.append(norm)
        return seen

    @field_validator("cuisines")
    @classmethod
    def _validate_cuisines(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        out: list[str] = []
        for raw in value:
            cleaned = strip_control_chars(raw).strip().lower()
            if cleaned not in ALLOWED_CUISINES:
                raise ValueError("Unsupported cuisine")
            if cleaned not in out:
                out.append(cleaned)
        return out

    @field_validator("dislikes")
    @classmethod
    def _validate_dislikes(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        out: list[str] = []
        for raw in value:
            cleaned = strip_control_chars(raw).strip().lower()
            if not cleaned or len(cleaned) > MAX_DISLIKE_LEN or not DISLIKE_RE.fullmatch(cleaned):
                raise ValueError(
                    f"Dislike entries must be 1-{MAX_DISLIKE_LEN} lowercase alphanumeric, space, or hyphen chars"
                )
            if cleaned not in out:
                out.append(cleaned)
        return out

    @model_validator(mode="after")
    def _validate_budget_range(self) -> "PreferenceUpdateRequest":
        if (
            self.budget_min_paise is not None
            and self.budget_max_paise is not None
            and self.budget_max_paise < self.budget_min_paise
        ):
            raise ValueError("budget_max_paise must be >= budget_min_paise")
        return self


class CompactRestaurantPayload(BaseModel):
    """Compact favorite restaurant entry for the voice agent."""

    provider: str
    restaurant_id: str
    name: str


class CompactDishPayload(BaseModel):
    """Compact favorite dish entry for the voice agent."""

    provider: str
    restaurant_id: str
    item_id: str
    name: str
    restaurant_name: str | None = None
    price_paise: int
    order_count: int
    last_ordered_at: datetime | None


class CompactMoodDishPayload(BaseModel):
    """Compact mood-to-dish aggregation entry for the voice agent."""

    provider: str
    restaurant_id: str
    item_id: str
    name: str
    mood_tag: str
    order_count: int


class CompactTasteProfileResponse(BaseModel):
    """Compact structured taste profile for the agent (no PII or tokens)."""

    user_id: int
    preferences: PreferenceResponse
    favorite_restaurants: list[CompactRestaurantPayload]
    favorite_dishes: list[CompactDishPayload]
    mood_dishes: list[CompactMoodDishPayload]


class DeriveFavoritesFromOrderRequest(BaseModel):
    """Internal request to derive favorite dish counts from a verified persisted order."""

    model_config = ConfigDict(extra="forbid")

    user_id: int = Field(ge=1)
    order_id: int = Field(ge=1)


def _serialize_preferences(pref: PreferenceRecord) -> PreferenceResponse:
    return PreferenceResponse(
        user_id=pref.user_id,
        cuisines=pref.cuisines,
        spice_level=SpiceLevel(pref.spice_level) if pref.spice_level else None,
        diet=DietType(pref.diet) if pref.diet else None,
        allergies=[AllergyType(a) for a in pref.allergies],
        budget_min_paise=pref.budget_min_paise,
        budget_max_paise=pref.budget_max_paise,
        dislikes=pref.dislikes,
        updated_at=pref.updated_at,
    )


def _serialize_compact_restaurant(r: FavoriteRestaurantRecord) -> CompactRestaurantPayload:
    return CompactRestaurantPayload(
        provider=r.provider,
        restaurant_id=r.restaurant_id,
        name=r.name,
    )


def _serialize_compact_dish(d: FavoriteDishRecord) -> CompactDishPayload:
    return CompactDishPayload(
        provider=d.provider,
        restaurant_id=d.restaurant_id,
        item_id=d.item_id,
        name=d.name,
        restaurant_name=d.restaurant_name,
        price_paise=d.price_paise,
        order_count=d.order_count,
        last_ordered_at=d.last_ordered_at,
    )


def _serialize_mood_dish(m: MoodDishStatRecord) -> CompactMoodDishPayload:
    return CompactMoodDishPayload(
        provider=m.provider,
        restaurant_id=m.restaurant_id,
        item_id=m.item_id,
        name=m.name,
        mood_tag=m.mood_tag,
        order_count=m.order_count,
    )


def _upsert_kwargs_from_body(body: PreferenceUpdateRequest) -> dict[str, object]:
    fields = body.model_fields_set
    return {
        "cuisines": body.cuisines if "cuisines" in fields else _UNSET,
        "spice_level": body.spice_level.value if "spice_level" in fields and body.spice_level else (None if "spice_level" in fields else _UNSET),
        "diet": body.diet.value if "diet" in fields and body.diet else (None if "diet" in fields else _UNSET),
        "allergies": [a.value for a in body.allergies] if "allergies" in fields and body.allergies is not None else (_UNSET if "allergies" not in fields else []),
        "budget_min_paise": body.budget_min_paise if "budget_min_paise" in fields else _UNSET,
        "budget_max_paise": body.budget_max_paise if "budget_max_paise" in fields else _UNSET,
        "dislikes": body.dislikes if "dislikes" in fields else _UNSET,
    }


@router.get("", response_model=PreferenceResponse)
async def get_my_preferences(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> PreferenceResponse:
    """Return the authenticated user's saved food preferences."""
    pref = await get_user_preferences(user.numeric_user_id)
    return _serialize_preferences(pref)


@router.put(
    "",
    response_model=PreferenceResponse,
    dependencies=[Depends(require_csrf_protection)],
)
async def update_my_preferences(
    body: PreferenceUpdateRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> PreferenceResponse:
    """Update the authenticated user's saved food preferences."""
    kwargs = _upsert_kwargs_from_body(body)
    pref = await upsert_user_preferences(user.numeric_user_id, **kwargs)  # type: ignore[arg-type]
    return _serialize_preferences(pref)


@internal_router.get("/preferences/{user_id}", response_model=PreferenceResponse)
async def get_user_preferences_internal(
    user_id: int,
    _: Annotated[None, Depends(verify_agent_secret)],
) -> PreferenceResponse:
    """Fetch user preferences for the voice agent (X-Agent-Secret required)."""
    pref = await get_user_preferences(user_id)
    return _serialize_preferences(pref)


@internal_router.put("/preferences/{user_id}", response_model=PreferenceResponse)
async def update_user_preferences_internal(
    user_id: int,
    body: PreferenceUpdateRequest,
    _: Annotated[None, Depends(verify_agent_secret)],
) -> PreferenceResponse:
    """Update user preferences from the voice agent (X-Agent-Secret required)."""
    kwargs = _upsert_kwargs_from_body(body)
    pref = await upsert_user_preferences(user_id, **kwargs)  # type: ignore[arg-type]
    return _serialize_preferences(pref)


@internal_router.get("/taste-profile/{user_id}", response_model=CompactTasteProfileResponse)
async def get_compact_taste_profile_internal(
    user_id: int,
    _: Annotated[None, Depends(verify_agent_secret)],
) -> CompactTasteProfileResponse:
    """Fetch compact structured taste profile for the voice agent (X-Agent-Secret required)."""
    profile = await get_compact_agent_profile(user_id)
    return CompactTasteProfileResponse(
        user_id=profile.user_id,
        preferences=_serialize_preferences(profile.preferences),
        favorite_restaurants=[
            _serialize_compact_restaurant(r) for r in profile.favorite_restaurants
        ],
        favorite_dishes=[_serialize_compact_dish(d) for d in profile.favorite_dishes],
        mood_dishes=[_serialize_mood_dish(m) for m in profile.mood_dishes],
    )


@internal_router.post("/favorites/from-order", response_model=list[CompactDishPayload])
async def derive_favorites_from_order_internal(
    body: DeriveFavoritesFromOrderRequest,
    _: Annotated[None, Depends(verify_agent_secret)],
) -> list[CompactDishPayload]:
    """Upsert favorite dish counts/snapshots strictly from a verified persisted order."""
    try:
        dishes = await derive_favorites_from_verified_order(body.user_id, body.order_id)
    except VerifiedOrderNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Verified completed order not found",
        ) from exc
    return [_serialize_compact_dish(d) for d in dishes]
