"""Order history routes."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, model_validator

from app.api.auth import AuthenticatedUser, get_current_user
from app.api.livekit import _verify_agent_secret
from app.db.account_repositories import OrderRecord
from app.services.orders import create_internal_order, list_user_orders
from app.settings import settings

router = APIRouter(prefix="/api/orders", tags=["orders"])
internal_router = APIRouter(prefix="/api/internal", tags=["internal"])


class OrderItemResponse(BaseModel):
    """Order line item."""

    id: int
    item_id: str
    name: str
    quantity: int
    price_paise: int


class OrderResponse(BaseModel):
    """Order summary with items."""

    id: int
    provider: str
    provider_order_ref: str | None
    status: str
    total_paise: int
    restaurant_id: str
    restaurant_name: str
    placed_at: datetime
    items: list[OrderItemResponse]


class OrderListResponse(BaseModel):
    """Paginated order history response."""

    items: list[OrderResponse]
    total: int
    limit: int
    offset: int


def _serialize_order(order: OrderRecord) -> OrderResponse:
    return OrderResponse(
        id=order.id,
        provider=order.provider,
        provider_order_ref=order.provider_order_ref,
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


@router.get("", response_model=OrderListResponse)
async def get_orders(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> OrderListResponse:
    """List orders for the authenticated user, newest first."""
    orders, total = await list_user_orders(
        user.numeric_user_id,
        limit=limit,
        offset=offset,
    )
    return OrderListResponse(
        items=[_serialize_order(o) for o in orders],
        total=total,
        limit=limit,
        offset=offset,
    )


class InternalOrderItemInput(BaseModel):
    """Line item payload sent by the voice agent."""

    item_id: str = Field(default="unknown", min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=255)
    quantity: int = Field(gt=0)
    price_paise: int = Field(ge=0)


class InternalCreateOrderRequest(BaseModel):
    """Internal order persistence payload from the voice agent."""

    user_id: int = Field(gt=0)
    provider: Literal["SWIGGY", "ZOMATO"] = "SWIGGY"
    provider_order_ref: str = Field(min_length=1, max_length=128)
    idempotency_key: str = Field(min_length=1, max_length=128)
    status: Literal["SIMULATED", "PLACED"]
    total_paise: int = Field(gt=0)
    fees_paise: int = Field(default=0, ge=0)
    restaurant_id: str = Field(default="unknown", min_length=1, max_length=128)
    restaurant_name: str = Field(default="Unknown restaurant", min_length=1, max_length=255)
    placed_at: datetime
    items: list[InternalOrderItemInput] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_totals_and_mode(self) -> "InternalCreateOrderRequest":
        if not self.idempotency_key.strip():
            raise ValueError("idempotency_key must be non-empty.")
        items_sum = sum(item.price_paise * item.quantity for item in self.items)
        if items_sum + self.fees_paise != self.total_paise:
            raise ValueError("total_paise must equal sum(item.price_paise * item.quantity) + fees_paise.")
        return self


@internal_router.post("/orders", response_model=OrderResponse)
async def create_order_internal(
    body: InternalCreateOrderRequest,
    response: Response,
    x_agent_secret: Annotated[str | None, Header()] = None,
) -> OrderResponse:
    """Persist a placed or simulated order on behalf of the voice agent."""
    _verify_agent_secret(x_agent_secret)

    if settings.ordering_mode == "disabled":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ordering is disabled.",
        )
    if settings.ordering_mode == "simulated" and body.status != "SIMULATED":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="status must be SIMULATED when ORDERING_MODE=simulated.",
        )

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
    )
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return _serialize_order(order)
