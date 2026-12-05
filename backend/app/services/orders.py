"""Order history service."""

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
