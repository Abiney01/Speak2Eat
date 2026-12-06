"""Order history and persistence service."""

from datetime import datetime

from app.db.account_repositories import OrderRecord, get_order_repository


async def list_user_orders(
    user_id: int,
    *,
    limit: int,
    offset: int,
) -> tuple[list[OrderRecord], int]:
    """Return newest-first paginated orders with items for user_id."""
    repo = get_order_repository()
    return await repo.list_by_user(user_id, limit=limit, offset=offset)


async def create_internal_order(
    user_id: int,
    *,
    provider: str,
    provider_order_ref: str,
    idempotency_key: str,
    status: str,
    total_paise: int,
    restaurant_id: str,
    restaurant_name: str,
    items: list[tuple[str, str, int, int]],
    placed_at: datetime,
) -> tuple[OrderRecord, bool]:
    """Idempotently persist an order and its items for user_id.

    Returns (order, created) where created=False indicates an existing row was
    returned for the same (user_id, idempotency_key).
    """
    repo = get_order_repository()
    existing = await repo.get_by_idempotency_key(user_id, idempotency_key)
    if existing is not None:
        return existing, False

    created = await repo.create_order(
        user_id,
        provider=provider,
        provider_order_ref=provider_order_ref,
        idempotency_key=idempotency_key,
        status=status,
        total_paise=total_paise,
        restaurant_id=restaurant_id,
        restaurant_name=restaurant_name,
        items=items,
        placed_at=placed_at,
    )
    return created, True
