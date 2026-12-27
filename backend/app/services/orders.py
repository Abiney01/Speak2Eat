"""Order history and persistence service."""

from datetime import datetime
from enum import Enum

from app.db.account_repositories import OrderRecord, get_order_repository
from app.db.repositories.orders import DuplicateIdempotencyKeyError
from app.services.header_insight import invalidate_header_insight_cache


class IdempotencyConflictError(Exception):
    """Raised when an idempotency_key is reused with a different order payload."""


class IdempotencyRetryExhaustedError(Exception):
    """Raised when a concurrent duplicate rolled back and the retry also collided."""


def _enum_str(value: object) -> str:
    return str(value.value) if isinstance(value, Enum) else str(value)


def _matches_existing_order(
    existing: OrderRecord,
    *,
    provider: str,
    status: str,
    total_paise: int,
    restaurant_id: str,
    restaurant_name: str,
    items: list[tuple[str, str, int, int]],
) -> bool:
    # provider_order_ref and placed_at are deliberately excluded: a retried persist
    # or provider response may differ on ref/timestamp formatting for the same order.
    existing_items = sorted(
        (i.item_id, i.name, i.quantity, i.price_paise) for i in existing.items
    )
    return (
        _enum_str(existing.provider) == _enum_str(provider)
        and _enum_str(existing.status) == _enum_str(status)
        and existing.total_paise == total_paise
        and existing.restaurant_id == restaurant_id
        and existing.restaurant_name == restaurant_name
        and existing_items == sorted(items)
    )


async def list_user_orders(
    user_id: int,
    *,
    limit: int,
    cursor: tuple[datetime, int] | None = None,
) -> tuple[list[OrderRecord], bool]:
    """Return (orders newest-first up to limit, has_more) using (placed_at, id) cursor."""
    repo = get_order_repository()
    return await repo.list_by_user_cursor(user_id, limit=limit, cursor=cursor)


async def get_user_order(user_id: int, order_id: int) -> OrderRecord | None:
    """Return a single order if owned by user_id, else None."""
    repo = get_order_repository()
    return await repo.get_by_id_for_user(user_id, order_id)


async def create_internal_order(
    user_id: int,
    *,
    provider: str,
    provider_order_ref: str | None,
    idempotency_key: str,
    status: str,
    total_paise: int,
    restaurant_id: str,
    restaurant_name: str,
    items: list[tuple[str, str, int, int]],
    placed_at: datetime,
    mood_tags: list[str] | None = None,
) -> tuple[OrderRecord, bool]:
    """Idempotently persist an order and its items for user_id.

    Resolves concurrent duplicates via the (user_id, idempotency_key) unique
    constraint. Agent FAILED rows use a derived `<key>:failed` idempotency key so
    a subsequent retry with a fresh key never conflicts with a FAILED row.
    """
    repo = get_order_repository()
    for attempt in range(2):
        try:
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
                mood_tags=mood_tags,
            )
            invalidate_header_insight_cache(user_id)
            return created, True
        except DuplicateIdempotencyKeyError as exc:
            existing = await repo.get_by_idempotency_key(user_id, idempotency_key)
            if existing is None:
                if attempt == 0:
                    continue
                raise IdempotencyRetryExhaustedError("Concurrent order write rolled back; please retry.") from exc
            if not _matches_existing_order(
                existing,
                provider=provider,
                status=status,
                total_paise=total_paise,
                restaurant_id=restaurant_id,
                restaurant_name=restaurant_name,
                items=items,
            ):
                raise IdempotencyConflictError("Idempotency key reused with a different order payload.") from exc
            return existing, False
    raise AssertionError("unreachable")
