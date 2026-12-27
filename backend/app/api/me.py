"""Authenticated user profile and delivery address routes."""

import re
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.auth import AuthenticatedUser, get_current_user
from app.db.account_repositories import AddressRecord
from app.db.repositories import get_user_repository
from app.security import require_csrf_protection
from app.services.addresses import (
    create_address,
    delete_address,
    list_addresses,
    update_address,
)
from app.services.favorites import wipe_user_taste_data
from app.services.header_insight import get_header_insight
from app.services.validation import strip_control_chars

router = APIRouter(prefix="/api/me", tags=["me"])

_PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")
_PHONE_RE = re.compile(r"^[+]?[0-9][0-9\s-]{5,18}[0-9]$")


class ProfileResponse(BaseModel):
    """Authenticated user's profile."""

    user_id: str
    email: str
    name: str | None
    phone: str | None


class ProfileUpdateRequest(BaseModel):
    """Patch payload for updating user profile fields."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    phone: str | None = Field(default=None, min_length=7, max_length=20)

    @field_validator("name", "phone", mode="before")
    @classmethod
    def _clean_optional_text(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = strip_control_chars(value)
            return cleaned if cleaned else None
        return value

    @field_validator("phone")
    @classmethod
    def _validate_phone(cls, value: str | None) -> str | None:
        if value is not None and not _PHONE_RE.fullmatch(value):
            raise ValueError("Invalid phone number format")
        return value


class AddressResponse(BaseModel):
    """User delivery address response."""

    id: int
    label: str
    line1: str
    line2: str | None
    city: str
    pincode: str
    is_default: bool
    created_at: datetime


class AddressCreateRequest(BaseModel):
    """Payload to create a new delivery address."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=64)
    line1: str = Field(min_length=1, max_length=255)
    line2: str | None = Field(default=None, max_length=255)
    city: str = Field(min_length=1, max_length=100)
    pincode: str = Field(min_length=6, max_length=10)
    is_default: bool = False

    @field_validator("label", "line1", "city", "pincode", mode="before")
    @classmethod
    def _clean_required_text(cls, value: object) -> object:
        if isinstance(value, str):
            return strip_control_chars(value)
        return value

    @field_validator("line2", mode="before")
    @classmethod
    def _clean_optional_line2(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = strip_control_chars(value)
            return cleaned if cleaned else None
        return value

    @field_validator("pincode")
    @classmethod
    def _validate_pincode(cls, value: str) -> str:
        if not _PINCODE_RE.fullmatch(value):
            raise ValueError("Pincode must be a 6-digit Indian postal code")
        return value


class AddressUpdateRequest(BaseModel):
    """Payload to update an existing delivery address."""

    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, min_length=1, max_length=64)
    line1: str | None = Field(default=None, min_length=1, max_length=255)
    line2: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, min_length=1, max_length=100)
    pincode: str | None = Field(default=None, min_length=6, max_length=10)
    is_default: bool | None = None

    @field_validator("label", "line1", "city", "pincode", mode="before")
    @classmethod
    def _clean_text(cls, value: object) -> object:
        if isinstance(value, str):
            return strip_control_chars(value)
        return value

    @field_validator("line2", mode="before")
    @classmethod
    def _clean_optional_line2(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = strip_control_chars(value)
            return cleaned if cleaned else None
        return value

    @field_validator("pincode")
    @classmethod
    def _validate_pincode(cls, value: str | None) -> str | None:
        if value is not None and not _PINCODE_RE.fullmatch(value):
            raise ValueError("Pincode must be a 6-digit Indian postal code")
        return value


def _serialize_address(record: AddressRecord) -> AddressResponse:
    return AddressResponse(
        id=record.id,
        label=record.label,
        line1=record.line1,
        line2=record.line2,
        city=record.city,
        pincode=record.pincode,
        is_default=record.is_default,
        created_at=record.created_at,
    )


@router.get("/profile", response_model=ProfileResponse)
async def get_profile(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ProfileResponse:
    """Return the authenticated user's profile."""
    repo = get_user_repository()
    record = await repo.get_by_id(user.numeric_user_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return ProfileResponse(
        user_id=user.user_id,
        email=record.email,
        name=record.name,
        phone=record.phone,
    )


@router.patch(
    "/profile",
    response_model=ProfileResponse,
    dependencies=[Depends(require_csrf_protection)],
)
async def patch_profile(
    body: ProfileUpdateRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ProfileResponse:
    """Update optional profile fields for the authenticated user."""
    repo = get_user_repository()
    update_name = "name" in body.model_fields_set
    update_phone = "phone" in body.model_fields_set
    record = await repo.update_profile(
        user.numeric_user_id,
        name=body.name,
        phone=body.phone,
        update_name=update_name,
        update_phone=update_phone,
    )
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return ProfileResponse(
        user_id=user.user_id,
        email=record.email,
        name=record.name,
        phone=record.phone,
    )


@router.get("/addresses", response_model=list[AddressResponse])
async def get_addresses(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> list[AddressResponse]:
    """List delivery addresses for the authenticated user."""
    rows = await list_addresses(user.numeric_user_id)
    return [_serialize_address(r) for r in rows]


@router.post(
    "/addresses",
    response_model=AddressResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf_protection)],
)
async def post_address(
    body: AddressCreateRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> AddressResponse:
    """Create a delivery address for the authenticated user."""
    row = await create_address(
        user.numeric_user_id,
        label=body.label,
        line1=body.line1,
        line2=body.line2,
        city=body.city,
        pincode=body.pincode,
        is_default=body.is_default,
    )
    return _serialize_address(row)


@router.patch(
    "/addresses/{address_id}",
    response_model=AddressResponse,
    dependencies=[Depends(require_csrf_protection)],
)
async def patch_address(
    address_id: int,
    body: AddressUpdateRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> AddressResponse:
    """Update a delivery address owned by the authenticated user."""
    updates: dict[str, object] = {}
    for field_name in ("label", "line1", "line2", "city", "pincode", "is_default"):
        if field_name in body.model_fields_set:
            value = getattr(body, field_name)
            if field_name != "line2" and value is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"{field_name} cannot be null",
                )
            updates[field_name] = value

    updated = await update_address(address_id, user.numeric_user_id, updates=updates)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Address not found",
        )
    return _serialize_address(updated)


@router.delete(
    "/addresses/{address_id}",
    dependencies=[Depends(require_csrf_protection)],
)
async def remove_address(
    address_id: int,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> dict[str, str]:
    """Delete a delivery address owned by the authenticated user."""
    deleted = await delete_address(address_id, user.numeric_user_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Address not found",
        )
    return {"status": "deleted"}


class HeaderInsightCardResponse(BaseModel):
    """One rotating card in the header insight response."""

    kind: str
    badge: str
    line1: str
    line2: str
    highlight: str


class HeaderInsightResponse(BaseModel):
    """Authenticated user's rotating 3-card header insight payload."""

    time_slot: str
    has_history: bool
    source: str
    cards: list[HeaderInsightCardResponse]


@router.get("/header-insight", response_model=HeaderInsightResponse)
async def get_my_header_insight(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> HeaderInsightResponse:
    """Return cached or freshly computed rotating header insight cards."""
    result = await get_header_insight(user.numeric_user_id)
    return HeaderInsightResponse(
        time_slot=result.time_slot,
        has_history=result.has_history,
        source=result.source,
        cards=[
            HeaderInsightCardResponse(
                kind=c.kind,
                badge=c.badge,
                line1=c.line1,
                line2=c.line2,
                highlight=c.highlight,
            )
            for c in result.cards
        ],
    )


@router.delete(
    "/taste-data",
    dependencies=[Depends(require_csrf_protection)],
)
async def delete_my_taste_data(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> dict[str, str]:
    """Wipe all saved preferences, favorites, and order mood tags for the current user."""
    await wipe_user_taste_data(user.numeric_user_id)
    return {"status": "deleted"}
