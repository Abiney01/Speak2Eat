"""Order history routes."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.api.auth import AuthenticatedUser, get_current_user
from app.db.account_repositories import OrderRecord
from app.services.orders import list_user_orders

router = APIRouter(prefix="/api/orders", tags=["orders"])


class OrderItemResponse(BaseModel):
    """Order line item."""

    id: int
    name: str
    quantity: int
    price: Decimal


class OrderResponse(BaseModel):
    """Order summary with items."""

    id: int
    provider: str
    provider_order_ref: str | None
    status: str
    total: Decimal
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
        total=order.total,
        placed_at=order.placed_at,
        items=[
            OrderItemResponse(
                id=item.id,
                name=item.name,
                quantity=item.quantity,
                price=item.price,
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
