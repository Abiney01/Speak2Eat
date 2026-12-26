"""Order history routes."""

import base64
import binascii
import json
import logging
import unicodedata
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from pydantic import BaseModel, Field, ValidationInfo, field_validator, model_validator

from app.api.auth import AuthenticatedUser, get_current_user
from app.api.internal_auth import verify_agent_secret
from app.db.account_repositories import OrderRecord
from app.db.repositories.orders import InvalidOrderUserError
from app.services.history import (
    get_item_pairings,
    get_last_order,
    get_past_orders,
    get_usual_order,
)
from app.services.orders import (
    IdempotencyConflictError,
    IdempotencyRetryExhaustedError,
    create_internal_order,
    get_user_order,
    list_user_orders,
)
from app.settings import settings

logger = logging.getLogger("speak2eat.orders")

router = APIRouter(prefix="/api/orders", tags=["orders"])
internal_router = APIRouter(prefix="/api/internal", tags=["internal"])

MAX_ORDER_ITEMS = 50
MAX_ITEM_NAME_LENGTH = 120
MAX_RESTAURANT_NAME_LENGTH = 120
MAX_ITEM_QUANTITY = 50
MAX_PRICE_PAISE = 10_000_000
MAX_TOTAL_PAISE = 2_000_000_000
MAX_PG_INT = 2_147_483_647
MAX_PAGE_SIZE = 50
MAX_CURSOR_LENGTH = 256
MAX_FUTURE_SKEW = timedelta(minutes=5)
FAILED_KEY_SUFFIX = ":failed"


class OrderItemResponse(BaseModel):
    """Order line item."""

    id: int
    item_id: str
    name: str
    quantity: int
    price_paise: int


class OrderResponse(BaseModel):
    """Order summary with items (excludes idempotency_key and provider_order_ref)."""

    id: int
    provider: str
    status: str
    total_paise: int
    restaurant_id: str
    restaurant_name: str
    placed_at: datetime
    items: list[OrderItemResponse]


class OrderListResponse(BaseModel):
    """Cursor-paginated order history response."""

    items: list[OrderResponse]
    next_cursor: str | None = None
    has_more: bool = False


def _serialize_order(order: OrderRecord) -> OrderResponse:
    return OrderResponse(
        id=order.id,
        provider=order.provider,
        status=order.status,
        total_paise=order.total_paise,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant_name,
        placed_at=order.placed_at,
        items=[
            OrderItemResponse(
                id=item.id,
                item_id=item.item_id,
                name=item.name,
                quantity=item.quantity,
                price_paise=item.price_paise,
            )
            for item in order.items
        ],
    )


def _encode_cursor(placed_at: datetime, order_id: int) -> str:
    payload = json.dumps(
        {"placed_at": placed_at.astimezone(UTC).isoformat(), "id": order_id},
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii")


def _decode_cursor(raw: str) -> tuple[datetime, int]:
    try:
        decoded = base64.urlsafe_b64decode(raw.encode("ascii"))
        # Enforce strict urlsafe base64 without stray characters
        if base64.urlsafe_b64encode(decoded).decode("ascii") != raw:
            raise ValueError("non-canonical base64")
        data = json.loads(decoded.decode("utf-8"))
        if not isinstance(data, dict) or set(data.keys()) != {"placed_at", "id"}:
            raise ValueError("bad keys")
        order_id = data["id"]
        if isinstance(order_id, bool) or not isinstance(order_id, int) or not (1 <= order_id <= MAX_PG_INT):
            raise ValueError("bad id")
        placed_at_raw = data["placed_at"]
        if not isinstance(placed_at_raw, str):
            raise TypeError("bad placed_at")
        placed_at = datetime.fromisoformat(placed_at_raw)
        if placed_at.tzinfo is None:
            raise ValueError("naive placed_at")
        return placed_at.astimezone(UTC), order_id
    except (ValueError, KeyError, TypeError, UnicodeDecodeError, binascii.Error, OverflowError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid pagination cursor.",
        ) from exc


@router.get("", response_model=OrderListResponse)
async def get_orders(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    limit: int = Query(default=20, ge=1, le=MAX_PAGE_SIZE),
    cursor: str | None = Query(default=None, max_length=MAX_CURSOR_LENGTH),
) -> OrderListResponse:
    """List orders for the authenticated user, newest first."""
    decoded_cursor = _decode_cursor(cursor) if cursor else None
    orders, has_more = await list_user_orders(
        user.numeric_user_id,
        limit=limit,
        cursor=decoded_cursor,
    )
    next_cursor = _encode_cursor(orders[-1].placed_at, orders[-1].id) if has_more and orders else None
    return OrderListResponse(
        items=[_serialize_order(o) for o in orders],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.get("/{order_id}", response_model=OrderResponse)
async def get_order_detail(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    order_id: int = Path(ge=1, le=MAX_PG_INT),
) -> OrderResponse:
    """Return a single order for the authenticated user, or 404 if missing/unowned."""
    order = await get_user_order(user.numeric_user_id, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    return _serialize_order(order)


def _is_disallowed_char(ch: str) -> bool:
    code = ord(ch)
    if 0xD800 <= code <= 0xDFFF:
        return True  # lone surrogates
    if 0x202A <= code <= 0x202E or 0x2066 <= code <= 0x2069:
        return True  # bidi override / isolate controls
    return unicodedata.category(ch) == "Cc"


def _check_no_control_chars(value: str, info: ValidationInfo) -> str:
    field_name = info.field_name or "field"
    if any(_is_disallowed_char(ch) for ch in value):
        raise ValueError(f"{field_name} contains disallowed control characters.")
    if not value.strip():
        raise ValueError(f"{field_name} must be non-empty.")
    return value


class InternalOrderItemInput(BaseModel):
    """Line item payload sent by the voice agent."""

    item_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=MAX_ITEM_NAME_LENGTH)
    quantity: int = Field(gt=0, le=MAX_ITEM_QUANTITY)
    price_paise: int = Field(ge=0, le=MAX_PRICE_PAISE)

    @field_validator("item_id", "name")
    @classmethod
    def _validate_item_text(cls, value: str, info: ValidationInfo) -> str:
        return _check_no_control_chars(value, info)


class InternalCreateOrderRequest(BaseModel):
    """Internal order persistence payload from the voice agent."""

    user_id: int = Field(gt=0, le=MAX_PG_INT)
    provider: Literal["SWIGGY", "ZOMATO"] = "SWIGGY"
    provider_order_ref: str | None = Field(default=None, max_length=128)
    idempotency_key: str = Field(min_length=1, max_length=128)
    status: Literal["SIMULATED", "PLACED", "FAILED"]
    total_paise: int = Field(ge=0, le=MAX_TOTAL_PAISE)
    fees_paise: int = Field(default=0, ge=0, le=MAX_PRICE_PAISE)
    restaurant_id: str = Field(min_length=1, max_length=128)
    restaurant_name: str = Field(min_length=1, max_length=MAX_RESTAURANT_NAME_LENGTH)
    placed_at: datetime
    mood_tag: Literal["COMFORT", "LIGHT", "SPICY_CRAVING", "CELEBRATE", "QUICK", "HEALTHY"] | None = None
    items: list[InternalOrderItemInput] = Field(min_length=1, max_length=MAX_ORDER_ITEMS)

    @field_validator("mood_tag", mode="before")
    @classmethod
    def _normalize_mood_tag(cls, value: object) -> str | None:
        """Accept known mood tags case-insensitively; drop unknown values so orders never fail."""
        if not isinstance(value, str):
            return None
        cleaned = value.strip().upper()
        if cleaned in {"COMFORT", "LIGHT", "SPICY_CRAVING", "CELEBRATE", "QUICK", "HEALTHY"}:
            return cleaned
        return None

    @field_validator("idempotency_key", "restaurant_id", "restaurant_name")
    @classmethod
    def _validate_text(cls, value: str, info: ValidationInfo) -> str:
        return _check_no_control_chars(value, info)

    @field_validator("provider_order_ref")
    @classmethod
    def _validate_optional_ref(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is None:
            return None
        return _check_no_control_chars(value, info)

    @field_validator("placed_at")
    @classmethod
    def _validate_placed_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("placed_at must be timezone-aware.")
        utc_val = value.astimezone(UTC)
        if utc_val > datetime.now(UTC) + MAX_FUTURE_SKEW:
            raise ValueError("placed_at is too far in the future.")
        return utc_val

    @model_validator(mode="after")
    def _validate_totals_and_keys(self) -> "InternalCreateOrderRequest":
        items_sum = sum(item.price_paise * item.quantity for item in self.items)
        if items_sum + self.fees_paise != self.total_paise:
            raise ValueError("total_paise must equal sum(item.price_paise * item.quantity) + fees_paise.")
        has_failed_suffix = self.idempotency_key.endswith(FAILED_KEY_SUFFIX)
        if self.status == "FAILED" and not has_failed_suffix:
            raise ValueError("FAILED orders must use an idempotency_key ending in ':failed'.")
        if self.status != "FAILED" and has_failed_suffix:
            raise ValueError("Non-FAILED orders must not use an idempotency_key ending in ':failed'.")
        return self


@internal_router.post("/orders", response_model=OrderResponse)
async def create_order_internal(
    body: InternalCreateOrderRequest,
    response: Response,
    _: Annotated[None, Depends(verify_agent_secret)],
) -> OrderResponse:
    """Persist a placed, simulated, or failed order on behalf of the voice agent."""
    mode = settings.ordering_mode
    if mode == "disabled":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ordering is disabled.",
        )
    if body.status == "SIMULATED" and mode != "simulated":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="SIMULATED status is only allowed when ordering_mode is 'simulated'.",
        )
    if body.status == "PLACED" and mode != "live":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="PLACED status is only allowed when ordering_mode is 'live'.",
        )

    try:
        order, created = await create_internal_order(
            body.user_id,
            provider=body.provider,
            provider_order_ref=body.provider_order_ref,
            idempotency_key=body.idempotency_key,
            status=body.status,
            total_paise=body.total_paise,
            restaurant_id=body.restaurant_id,
            restaurant_name=body.restaurant_name,
            items=[(item.item_id, item.name, item.quantity, item.price_paise) for item in body.items],
            placed_at=body.placed_at,
            mood_tags=[body.mood_tag] if body.mood_tag else None,
        )
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except IdempotencyRetryExhaustedError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
            headers={"Retry-After": "1"},
        ) from exc
    except InvalidOrderUserError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Unknown user_id.",
        ) from exc

    logger.info(
        "Order persisted order_id=%d user_id=%d status=%s created=%s",
        order.id,
        body.user_id,
        order.status,
        created,
    )
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return _serialize_order(order)


class UsualItemResponse(BaseModel):
    """Line item in a usual order or past order summary (no prices)."""

    itemId: str
    name: str
    quantity: int


class UsualOrderResponse(BaseModel):
    """Computed usual order response for the voice agent (no prices)."""

    provider: str | None = None
    restaurantId: str | None = None
    restaurantName: str | None = None
    items: list[UsualItemResponse]
    timesOrdered: int
    lastOrderedAt: datetime | None = None
    confidence: Literal["repeated", "restaurant_only", "none"]


class LastOrderResponse(BaseModel):
    """Most recent successful order record for the voice agent."""

    orderId: int
    provider: str
    status: str
    restaurantId: str
    restaurantName: str
    totalPaise: int
    placedAt: datetime
    items: list[UsualItemResponse]


class PastOrderSummaryResponse(BaseModel):
    """Compact past order summary for the voice agent (no prices)."""

    orderId: int
    provider: str
    status: str
    restaurantId: str
    restaurantName: str
    placedAt: datetime
    items: list[UsualItemResponse]


class PairingItemResponse(BaseModel):
    """Item that co-occurs with a target item in the user's own orders."""

    itemId: str
    name: str
    restaurantId: str
    restaurantName: str
    coOccurrenceCount: int


@internal_router.get("/usual/{user_id}", response_model=UsualOrderResponse)
async def get_usual_order_internal(
    _: Annotated[None, Depends(verify_agent_secret)],
    user_id: int = Path(ge=1, le=MAX_PG_INT),
    restaurant_id: str | None = Query(default=None, max_length=128),
    restaurant_name: str | None = Query(default=None, max_length=MAX_RESTAURANT_NAME_LENGTH),
) -> UsualOrderResponse:
    """Return a user's usual order computed from their last 10 non-FAILED orders."""
    result = await get_usual_order(
        user_id,
        restaurant_id=restaurant_id,
        restaurant_name=restaurant_name,
    )
    return UsualOrderResponse(
        provider=result.provider,
        restaurantId=result.restaurant_id,
        restaurantName=result.restaurant_name,
        items=[
            UsualItemResponse(itemId=i.item_id, name=i.name, quantity=i.quantity)
            for i in result.items
        ],
        timesOrdered=result.times_ordered,
        lastOrderedAt=result.last_ordered_at,
        confidence=result.confidence,
    )


@internal_router.get("/last-order/{user_id}", response_model=LastOrderResponse | None)
async def get_last_order_internal(
    _: Annotated[None, Depends(verify_agent_secret)],
    user_id: int = Path(ge=1, le=MAX_PG_INT),
) -> LastOrderResponse | None:
    """Return the most recent successful order (SIMULATED or PLACED) for a user."""
    latest = await get_last_order(user_id)
    if latest is None:
        return None
    return LastOrderResponse(
        orderId=latest.order_id,
        provider=latest.provider,
        status=latest.status,
        restaurantId=latest.restaurant_id,
        restaurantName=latest.restaurant_name,
        totalPaise=latest.total_paise,
        placedAt=latest.placed_at,
        items=[
            UsualItemResponse(itemId=i.item_id, name=i.name, quantity=i.quantity)
            for i in latest.items
        ],
    )


@internal_router.get("/past-orders/{user_id}", response_model=list[PastOrderSummaryResponse])
async def get_past_orders_internal(
    _: Annotated[None, Depends(verify_agent_secret)],
    user_id: int = Path(ge=1, le=MAX_PG_INT),
    limit: int = Query(default=5, ge=1, le=100),
    restaurant_id: str | None = Query(default=None, max_length=128),
) -> list[PastOrderSummaryResponse]:
    """Return recent non-FAILED orders for a user (no prices)."""
    results = await get_past_orders(user_id, limit=limit, restaurant_id=restaurant_id)
    return [
        PastOrderSummaryResponse(
            orderId=o.order_id,
            provider=o.provider,
            status=o.status,
            restaurantId=o.restaurant_id,
            restaurantName=o.restaurant_name,
            placedAt=o.placed_at,
            items=[
                UsualItemResponse(itemId=i.item_id, name=i.name, quantity=i.quantity)
                for i in o.items
            ],
        )
        for o in results
    ]


@internal_router.get("/pairings/{user_id}", response_model=list[PairingItemResponse])
async def get_pairings_internal(
    _: Annotated[None, Depends(verify_agent_secret)],
    user_id: int = Path(ge=1, le=MAX_PG_INT),
    item_id: str = Query(min_length=1, max_length=128),
    restaurant_id: str | None = Query(default=None, max_length=128),
) -> list[PairingItemResponse]:
    """Return items that co-occur with item_id in the user's own orders (count >= 2)."""
    results = await get_item_pairings(
        user_id,
        item_id=item_id,
        restaurant_id=restaurant_id,
    )
    return [
        PairingItemResponse(
            itemId=p.item_id,
            name=p.name,
            restaurantId=p.restaurant_id,
            restaurantName=p.restaurant_name,
            coOccurrenceCount=p.co_occurrence_count,
        )
        for p in results
    ]
