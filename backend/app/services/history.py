"""Usual order, past orders, and item co-occurrence pairing services."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from app.db.repositories.favorites import get_favorite_repository
from app.db.repositories.orders import OrderRecord, get_order_repository

UsualConfidence = Literal["repeated", "restaurant_only", "none"]

# Explicit allowlist of successful OrderStatus values (schema.prisma enum OrderStatus: SIMULATED, PLACED, FAILED)
_SUCCESSFUL_ORDER_STATUSES = frozenset({"SIMULATED", "PLACED"})
_USUAL_WINDOW = 10
_HISTORY_SCAN_LIMIT = 100
_PAIRING_MIN_COUNT = 2
_MAX_PAST_ORDERS_LIMIT = 100


@dataclass(frozen=True)
class UsualOrderItem:
    """Line item in a usual order response (no price)."""

    item_id: str
    name: str
    quantity: int


@dataclass(frozen=True)
class UsualOrderResult:
    """Computed usual order for a user."""

    provider: str | None
    restaurant_id: str | None
    restaurant_name: str | None
    items: list[UsualOrderItem]
    times_ordered: int
    last_ordered_at: datetime | None
    confidence: UsualConfidence


@dataclass(frozen=True)
class PastOrderSummary:
    """Compact past order record for the agent (no price)."""

    order_id: int
    provider: str
    status: str
    restaurant_id: str
    restaurant_name: str
    placed_at: datetime
    items: list[UsualOrderItem]


@dataclass(frozen=True)
class ItemPairing:
    """Item that co-occurs with a target item in the user's own orders."""

    item_id: str
    name: str
    restaurant_id: str
    restaurant_name: str
    co_occurrence_count: int


def _normalize_name(raw: str) -> str:
    return " ".join(raw.strip().lower().split())


@dataclass(frozen=True)
class LastOrderRecord:
    """Most recent successful order record for the agent (includes total_paise)."""

    order_id: int
    provider: str
    status: str
    restaurant_id: str
    restaurant_name: str
    total_paise: int
    placed_at: datetime
    items: list[UsualOrderItem]


def _is_eligible(order: OrderRecord) -> bool:
    return order.status.upper() in _SUCCESSFUL_ORDER_STATUSES and bool(order.items)


def _filter_by_restaurant(
    orders: list[OrderRecord],
    *,
    restaurant_id: str | None = None,
    restaurant_name: str | None = None,
) -> list[OrderRecord]:
    if restaurant_id and restaurant_id.strip():
        rid = restaurant_id.strip()
        return [o for o in orders if o.restaurant_id == rid]
    if restaurant_name and restaurant_name.strip():
        target = _normalize_name(restaurant_name)
        exact = [o for o in orders if _normalize_name(o.restaurant_name) == target]
        if exact:
            return exact
        return [o for o in orders if target in _normalize_name(o.restaurant_name)]
    return orders


def _sort_newest_first(orders: list[OrderRecord]) -> list[OrderRecord]:
    return sorted(
        orders,
        key=lambda o: (o.placed_at.astimezone(UTC), o.id),
        reverse=True,
    )


async def get_usual_order(
    user_id: int,
    *,
    restaurant_id: str | None = None,
    restaurant_name: str | None = None,
) -> UsualOrderResult:
    """Compute a user's usual order from their last 10 non-FAILED orders.

    1. Most frequent identical item set (count >= 2); tie breaks to most recent.
    2. Fallback: most frequent restaurant + top 2 items by orderCount.
    3. Empty history: confidence="none".
    """
    orders, _ = await get_order_repository().list_by_user(
        user_id, limit=_HISTORY_SCAN_LIMIT, offset=0
    )
    eligible = _sort_newest_first([o for o in orders if _is_eligible(o)])
    scoped = _filter_by_restaurant(
        eligible,
        restaurant_id=restaurant_id,
        restaurant_name=restaurant_name,
    )
    window = scoped[:_USUAL_WINDOW]
    if not window:
        return UsualOrderResult(
            provider=None,
            restaurant_id=None,
            restaurant_name=None,
            items=[],
            times_ordered=0,
            last_ordered_at=None,
            confidence="none",
        )

    # 1. Group by identical item set (provider, restaurant_id, sorted (item_id, quantity))
    groups: dict[tuple[str, str, tuple[tuple[str, int], ...]], list[OrderRecord]] = {}
    for order in window:
        item_sig = tuple(sorted((item.item_id, item.quantity) for item in order.items))
        key = (order.provider, order.restaurant_id, item_sig)
        groups.setdefault(key, []).append(order)

    best_group: list[OrderRecord] | None = None
    best_score: tuple[int, datetime, int] | None = None
    for group_orders in groups.values():
        if len(group_orders) < 2:
            continue
        newest = group_orders[0]
        score = (len(group_orders), newest.placed_at.astimezone(UTC), newest.id)
        if best_score is None or score > best_score:
            best_score = score
            best_group = group_orders

    if best_group is not None:
        newest = best_group[0]
        items = [
            UsualOrderItem(item_id=i.item_id, name=i.name, quantity=i.quantity)
            for i in newest.items
        ]
        return UsualOrderResult(
            provider=newest.provider,
            restaurant_id=newest.restaurant_id,
            restaurant_name=newest.restaurant_name,
            items=items,
            times_ordered=len(best_group),
            last_ordered_at=newest.placed_at,
            confidence="repeated",
        )

    # 2. Fallback: most frequent restaurant + top 2 items by orderCount
    rest_groups: dict[tuple[str, str], list[OrderRecord]] = {}
    for order in window:
        rest_groups.setdefault((order.provider, order.restaurant_id), []).append(order)

    best_rest_key: tuple[str, str] | None = None
    best_rest_score: tuple[int, datetime, int] | None = None
    for rkey, rorders in rest_groups.items():
        newest = rorders[0]
        score = (len(rorders), newest.placed_at.astimezone(UTC), newest.id)
        if best_rest_score is None or score > best_rest_score:
            best_rest_score = score
            best_rest_key = rkey

    assert best_rest_key is not None
    rest_provider, rest_id = best_rest_key
    rest_orders = rest_groups[best_rest_key]
    newest_rest_order = rest_orders[0]

    # Prefer FavoriteDish order_count for this restaurant if available
    fav_dishes = await get_favorite_repository().list_dishes(user_id)
    matching_favs = [
        d
        for d in fav_dishes
        if d.provider.upper() == rest_provider.upper()
        and d.restaurant_id == rest_id
        and d.order_count > 0
    ]
    matching_favs.sort(
        key=lambda d: (
            d.order_count,
            d.last_ordered_at.astimezone(UTC)
            if d.last_ordered_at is not None
            else datetime.min.replace(tzinfo=UTC),
        ),
        reverse=True,
    )

    if matching_favs:
        top_items = [
            UsualOrderItem(item_id=d.item_id, name=d.name, quantity=1)
            for d in matching_favs[:2]
        ]
    else:
        item_counts: Counter[str] = Counter()
        item_names: dict[str, str] = {}
        item_last_seen: dict[str, tuple[datetime, int]] = {}
        for order in rest_orders:
            seen_in_order: set[str] = set()
            ts_key = (order.placed_at.astimezone(UTC), order.id)
            for item in order.items:
                if item.item_id in seen_in_order:
                    continue
                seen_in_order.add(item.item_id)
                item_counts[item.item_id] += 1
                item_names.setdefault(item.item_id, item.name)
                if item.item_id not in item_last_seen or ts_key > item_last_seen[item.item_id]:
                    item_last_seen[item.item_id] = ts_key
        ranked_item_ids = sorted(
            item_counts.keys(),
            key=lambda iid: (item_counts[iid], item_last_seen[iid]),
            reverse=True,
        )[:2]
        top_items = [
            UsualOrderItem(item_id=iid, name=item_names[iid], quantity=1)
            for iid in ranked_item_ids
        ]

    return UsualOrderResult(
        provider=rest_provider,
        restaurant_id=rest_id,
        restaurant_name=newest_rest_order.restaurant_name,
        items=top_items,
        times_ordered=len(rest_orders),
        last_ordered_at=newest_rest_order.placed_at,
        confidence="restaurant_only",
    )


async def get_last_order(user_id: int) -> LastOrderRecord | None:
    """Return the single most recent successful order (SIMULATED or PLACED) by placed_at DESC."""
    orders, _ = await get_order_repository().list_by_user(
        user_id, limit=_HISTORY_SCAN_LIMIT, offset=0
    )
    eligible = _sort_newest_first([o for o in orders if _is_eligible(o)])
    if not eligible:
        return None
    latest = eligible[0]
    return LastOrderRecord(
        order_id=latest.id,
        provider=latest.provider,
        status=latest.status,
        restaurant_id=latest.restaurant_id,
        restaurant_name=latest.restaurant_name,
        total_paise=int(latest.total_paise),
        placed_at=latest.placed_at,
        items=[
            UsualOrderItem(item_id=i.item_id, name=i.name, quantity=i.quantity)
            for i in latest.items
        ],
    )


async def get_past_orders(
    user_id: int,
    *,
    limit: int = 5,
    restaurant_id: str | None = None,
) -> list[PastOrderSummary]:
    """Return recent non-FAILED orders for a user (no prices)."""
    capped_limit = max(1, min(limit, _MAX_PAST_ORDERS_LIMIT))
    orders, _ = await get_order_repository().list_by_user(
        user_id, limit=_HISTORY_SCAN_LIMIT, offset=0
    )
    eligible = _sort_newest_first([o for o in orders if _is_eligible(o)])
    scoped = _filter_by_restaurant(eligible, restaurant_id=restaurant_id)
    return [
        PastOrderSummary(
            order_id=o.id,
            provider=o.provider,
            status=o.status,
            restaurant_id=o.restaurant_id,
            restaurant_name=o.restaurant_name,
            placed_at=o.placed_at,
            items=[
                UsualOrderItem(item_id=i.item_id, name=i.name, quantity=i.quantity)
                for i in o.items
            ],
        )
        for o in scoped[:capped_limit]
    ]


async def get_item_pairings(
    user_id: int,
    *,
    item_id: str,
    restaurant_id: str | None = None,
    min_count: int = _PAIRING_MIN_COUNT,
) -> list[ItemPairing]:
    """Return items that co-occur with item_id in the user's own orders (count >= min_count)."""
    target_id = item_id.strip()
    if not target_id:
        return []
    orders, _ = await get_order_repository().list_by_user(
        user_id, limit=_HISTORY_SCAN_LIMIT, offset=0
    )
    eligible = _sort_newest_first([o for o in orders if _is_eligible(o)])
    scoped = _filter_by_restaurant(eligible, restaurant_id=restaurant_id)

    co_counts: Counter[tuple[str, str]] = Counter()
    meta: dict[tuple[str, str], tuple[str, str]] = {}
    for order in scoped:
        order_item_ids = {i.item_id for i in order.items}
        if target_id not in order_item_ids:
            continue
        # Count distinct co-occurring items once per order
        seen_in_order: set[tuple[str, str]] = set()
        for item in order.items:
            if item.item_id == target_id:
                continue
            key = (order.restaurant_id, item.item_id)
            if key in seen_in_order:
                continue
            seen_in_order.add(key)
            co_counts[key] += 1
            meta.setdefault(key, (item.name, order.restaurant_name))

    results = [
        ItemPairing(
            item_id=co_item_id,
            name=meta[(rest_id, co_item_id)][0],
            restaurant_id=rest_id,
            restaurant_name=meta[(rest_id, co_item_id)][1],
            co_occurrence_count=count,
        )
        for (rest_id, co_item_id), count in co_counts.items()
        if count >= min_count
    ]
    results.sort(key=lambda p: (-p.co_occurrence_count, p.name.lower(), p.item_id))
    return results
