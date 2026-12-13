"""Authenticated user favorite restaurants and dishes CRUD routes."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.auth import AuthenticatedUser, get_current_user
from app.db.account_repositories import FavoriteDishRecord, FavoriteRestaurantRecord
from app.db.repositories.favorites import (
    DuplicateFavoriteError,
    FavoriteLimitExceededError,
)
from app.security import require_csrf_protection
from app.services.favorites import (
    add_favorite_dish,
    add_favorite_restaurant,
    delete_favorite_dish,
    delete_favorite_restaurant,
    list_favorite_dishes,
    list_favorite_restaurants,
    update_favorite_dish,
    update_favorite_restaurant,
)
from app.services.validation import strip_control_chars

router = APIRouter(prefix="/api/favorites", tags=["favorites"])

MAX_ID_LENGTH = 128
MAX_NAME_LENGTH = 120
MAX_PRICE_PAISE = 10_000_000


def _normalize_provider(value: object) -> object:
    if isinstance(value, str):
        return strip_control_chars(value).strip().upper()
    return value


def _clean_required_text(value: object) -> object:
    if isinstance(value, str):
        cleaned = strip_control_chars(value).strip()
        if not cleaned:
            raise ValueError("Value must not be empty")
        return cleaned
    return value


class FavoriteRestaurantResponse(BaseModel):
    """Favorite restaurant response."""

    id: int
    provider: str
    restaurant_id: str
    name: str
    created_at: datetime


class FavoriteRestaurantCreateRequest(BaseModel):
    """Create a favorite restaurant."""

    model_config = ConfigDict(extra="forbid")

    provider: Literal["SWIGGY", "ZOMATO"] = "SWIGGY"
    restaurant_id: str = Field(min_length=1, max_length=MAX_ID_LENGTH)
    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)

    @field_validator("provider", mode="before")
    @classmethod
    def _clean_provider(cls, value: object) -> object:
        return _normalize_provider(value)

    @field_validator("restaurant_id", "name", mode="before")
    @classmethod
    def _clean_text(cls, value: object) -> object:
        return _clean_required_text(value)


class FavoriteRestaurantUpdateRequest(BaseModel):
    """Update a favorite restaurant's display name."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)

    @field_validator("name", mode="before")
    @classmethod
    def _clean_name(cls, value: object) -> object:
        return _clean_required_text(value)


class FavoriteDishResponse(BaseModel):
    """Favorite dish response."""

    id: int
    provider: str
    restaurant_id: str
    item_id: str
    name: str
    price_paise: int
    last_ordered_at: datetime | None
    order_count: int
    created_at: datetime


class FavoriteDishCreateRequest(BaseModel):
    """Create a manual favorite dish (order_count starts at 0)."""

    model_config = ConfigDict(extra="forbid")

    provider: Literal["SWIGGY", "ZOMATO"] = "SWIGGY"
    restaurant_id: str = Field(min_length=1, max_length=MAX_ID_LENGTH)
    item_id: str = Field(min_length=1, max_length=MAX_ID_LENGTH)
    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)
    price_paise: int = Field(ge=0, le=MAX_PRICE_PAISE)

    @field_validator("provider", mode="before")
    @classmethod
    def _clean_provider(cls, value: object) -> object:
        return _normalize_provider(value)

    @field_validator("restaurant_id", "item_id", "name", mode="before")
    @classmethod
    def _clean_text(cls, value: object) -> object:
        return _clean_required_text(value)


class FavoriteDishUpdateRequest(BaseModel):
    """Update snapshot fields of a favorite dish."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=MAX_NAME_LENGTH)
    price_paise: int | None = Field(default=None, ge=0, le=MAX_PRICE_PAISE)

    @field_validator("name", mode="before")
    @classmethod
    def _clean_name(cls, value: object) -> object:
        if value is None:
            return None
        return _clean_required_text(value)


def _serialize_restaurant(rec: FavoriteRestaurantRecord) -> FavoriteRestaurantResponse:
    return FavoriteRestaurantResponse(
        id=rec.id,
        provider=rec.provider,
        restaurant_id=rec.restaurant_id,
        name=rec.name,
        created_at=rec.created_at,
    )


def _serialize_dish(rec: FavoriteDishRecord) -> FavoriteDishResponse:
    return FavoriteDishResponse(
        id=rec.id,
        provider=rec.provider,
        restaurant_id=rec.restaurant_id,
        item_id=rec.item_id,
        name=rec.name,
        price_paise=rec.price_paise,
        last_ordered_at=rec.last_ordered_at,
        order_count=rec.order_count,
        created_at=rec.created_at,
    )


@router.get("/restaurants", response_model=list[FavoriteRestaurantResponse])
async def get_favorite_restaurants(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> list[FavoriteRestaurantResponse]:
    """List the authenticated user's favorite restaurants."""
    rows = await list_favorite_restaurants(user.numeric_user_id)
    return [_serialize_restaurant(r) for r in rows]


@router.post(
    "/restaurants",
    response_model=FavoriteRestaurantResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf_protection)],
)
async def create_favorite_restaurant(
    body: FavoriteRestaurantCreateRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> FavoriteRestaurantResponse:
    """Add a restaurant to the authenticated user's favorites."""
    try:
        rec = await add_favorite_restaurant(
            user.numeric_user_id,
            provider=body.provider,
            restaurant_id=body.restaurant_id,
            name=body.name,
        )
    except DuplicateFavoriteError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Restaurant is already in favorites",
        ) from exc
    except FavoriteLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    return _serialize_restaurant(rec)


@router.patch(
    "/restaurants/{favorite_id}",
    response_model=FavoriteRestaurantResponse,
    dependencies=[Depends(require_csrf_protection)],
)
async def patch_favorite_restaurant(
    favorite_id: int,
    body: FavoriteRestaurantUpdateRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> FavoriteRestaurantResponse:
    """Update an owned favorite restaurant."""
    updated = await update_favorite_restaurant(
        favorite_id, user.numeric_user_id, name=body.name
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Favorite restaurant not found",
        )
    return _serialize_restaurant(updated)


@router.delete(
    "/restaurants/{favorite_id}",
    dependencies=[Depends(require_csrf_protection)],
)
async def remove_favorite_restaurant(
    favorite_id: int,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> dict[str, str]:
    """Delete an owned favorite restaurant."""
    deleted = await delete_favorite_restaurant(favorite_id, user.numeric_user_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Favorite restaurant not found",
        )
    return {"status": "deleted"}


@router.get("/dishes", response_model=list[FavoriteDishResponse])
async def get_favorite_dishes(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> list[FavoriteDishResponse]:
    """List the authenticated user's favorite dishes."""
    rows = await list_favorite_dishes(user.numeric_user_id)
    return [_serialize_dish(d) for d in rows]


@router.post(
    "/dishes",
    response_model=FavoriteDishResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf_protection)],
)
async def create_favorite_dish(
    body: FavoriteDishCreateRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> FavoriteDishResponse:
    """Add a dish to the authenticated user's favorites."""
    try:
        rec = await add_favorite_dish(
            user.numeric_user_id,
            provider=body.provider,
            restaurant_id=body.restaurant_id,
            item_id=body.item_id,
            name=body.name,
            price_paise=body.price_paise,
        )
    except DuplicateFavoriteError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Dish is already in favorites",
        ) from exc
    except FavoriteLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    return _serialize_dish(rec)


@router.patch(
    "/dishes/{favorite_id}",
    response_model=FavoriteDishResponse,
    dependencies=[Depends(require_csrf_protection)],
)
async def patch_favorite_dish(
    favorite_id: int,
    body: FavoriteDishUpdateRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> FavoriteDishResponse:
    """Update an owned favorite dish."""
    updated = await update_favorite_dish(
        favorite_id,
        user.numeric_user_id,
        name=body.name,
        price_paise=body.price_paise,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Favorite dish not found",
        )
    return _serialize_dish(updated)


@router.delete(
    "/dishes/{favorite_id}",
    dependencies=[Depends(require_csrf_protection)],
)
async def remove_favorite_dish(
    favorite_id: int,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> dict[str, str]:
    """Delete an owned favorite dish."""
    deleted = await delete_favorite_dish(favorite_id, user.numeric_user_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Favorite dish not found",
        )
    return {"status": "deleted"}
