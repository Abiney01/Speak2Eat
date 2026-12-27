"""Favorite restaurants and dishes repositories."""

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from typing import Protocol

from prisma.errors import UniqueViolationError

from app.db.repositories.orders import get_order_repository
from app.db.session import db, ensure_db_connected

MAX_FAVORITES_PER_LIST = 50


class DuplicateFavoriteError(Exception):
    """Raised when a favorite restaurant or dish already exists for the user."""


class FavoriteLimitExceededError(Exception):
    """Raised when adding a favorite exceeds MAX_FAVORITES_PER_LIST."""


def _enum_str(value: object) -> str:
    return str(value.value) if isinstance(value, Enum) else str(value)


@dataclass
class FavoriteRestaurantRecord:
    """Saved favorite restaurant record."""

    id: int
    user_id: int
    provider: str
    restaurant_id: str
    name: str
    created_at: datetime


@dataclass
class FavoriteDishRecord:
    """Saved favorite dish record."""

    id: int
    user_id: int
    provider: str
    restaurant_id: str
    item_id: str
    name: str
    price_paise: int
    last_ordered_at: datetime | None
    order_count: int
    created_at: datetime
    restaurant_name: str | None = None


@dataclass
class MoodDishStatRecord:
    """Derived dish-per-mood statistic aggregated from persisted orders."""

    provider: str
    restaurant_id: str
    item_id: str
    name: str
    mood_tag: str
    order_count: int
    last_ordered_at: datetime | None


class FavoriteRepository(Protocol):
    """Persistence interface for favorite restaurants and dishes."""

    async def list_restaurants(self, user_id: int) -> list[FavoriteRestaurantRecord]:
        """Return favorite restaurants for user_id, newest first."""
        ...

    async def add_restaurant(
        self,
        user_id: int,
        *,
        provider: str,
        restaurant_id: str,
        name: str,
    ) -> FavoriteRestaurantRecord:
        """Create a favorite restaurant for user_id."""
        ...

    async def update_restaurant(
        self,
        favorite_id: int,
        user_id: int,
        *,
        name: str,
    ) -> FavoriteRestaurantRecord | None:
        """Update name of an owned favorite restaurant."""
        ...

    async def delete_restaurant(self, favorite_id: int, user_id: int) -> bool:
        """Delete an owned favorite restaurant."""
        ...

    async def list_dishes(self, user_id: int) -> list[FavoriteDishRecord]:
        """Return favorite dishes for user_id ordered by order_count desc, last_ordered_at desc."""
        ...

    async def add_dish(
        self,
        user_id: int,
        *,
        provider: str,
        restaurant_id: str,
        item_id: str,
        name: str,
        price_paise: int,
    ) -> FavoriteDishRecord:
        """Create a manual favorite dish for user_id (order_count=0)."""
        ...

    async def update_dish(
        self,
        favorite_id: int,
        user_id: int,
        *,
        name: str | None = None,
        price_paise: int | None = None,
    ) -> FavoriteDishRecord | None:
        """Update snapshot fields of an owned favorite dish."""
        ...

    async def delete_dish(self, favorite_id: int, user_id: int) -> bool:
        """Delete an owned favorite dish."""
        ...

    async def upsert_dishes_from_order(
        self,
        user_id: int,
        *,
        provider: str,
        restaurant_id: str,
        placed_at: datetime,
        items: list[tuple[str, str, int]],
    ) -> list[FavoriteDishRecord]:
        """Increment order_count and update snapshots from a verified persisted order."""
        ...

    async def list_mood_dish_stats(self, user_id: int) -> list[MoodDishStatRecord]:
        """Return aggregated mood-to-dish stats derived from persisted orders."""
        ...

    async def delete_all_by_user(self, user_id: int) -> None:
        """Delete all favorite restaurants and dishes for user_id."""
        ...


def _to_restaurant_record(row: object) -> FavoriteRestaurantRecord:
    return FavoriteRestaurantRecord(
        id=row.id,  # type: ignore[attr-defined]
        user_id=row.userId,  # type: ignore[attr-defined]
        provider=_enum_str(row.provider),  # type: ignore[attr-defined]
        restaurant_id=row.restaurantId,  # type: ignore[attr-defined]
        name=row.name,  # type: ignore[attr-defined]
        created_at=row.createdAt,  # type: ignore[attr-defined]
    )


def _to_dish_record(row: object) -> FavoriteDishRecord:
    return FavoriteDishRecord(
        id=row.id,  # type: ignore[attr-defined]
        user_id=row.userId,  # type: ignore[attr-defined]
        provider=_enum_str(row.provider),  # type: ignore[attr-defined]
        restaurant_id=row.restaurantId,  # type: ignore[attr-defined]
        item_id=row.itemId,  # type: ignore[attr-defined]
        name=row.name,  # type: ignore[attr-defined]
        price_paise=int(row.pricePaise),  # type: ignore[attr-defined]
        last_ordered_at=getattr(row, "lastOrderedAt", None),
        order_count=int(row.orderCount),  # type: ignore[attr-defined]
        created_at=row.createdAt,  # type: ignore[attr-defined]
    )


class PrismaFavoriteRepository:
    """Prisma-backed favorite restaurant and dish repository."""

    async def list_restaurants(self, user_id: int) -> list[FavoriteRestaurantRecord]:
        await ensure_db_connected()
        rows = await db.favoriterestaurant.find_many(
            where={"userId": user_id},
            order={"createdAt": "desc"},
        )
        return [_to_restaurant_record(r) for r in rows]

    async def add_restaurant(
        self,
        user_id: int,
        *,
        provider: str,
        restaurant_id: str,
        name: str,
    ) -> FavoriteRestaurantRecord:
        await ensure_db_connected()
        count = await db.favoriterestaurant.count(where={"userId": user_id})
        if count >= MAX_FAVORITES_PER_LIST:
            raise FavoriteLimitExceededError(
                f"Maximum of {MAX_FAVORITES_PER_LIST} favorite restaurants reached"
            )
        try:
            row = await db.favoriterestaurant.create(
                data={
                    "userId": user_id,
                    "provider": provider.upper(),
                    "restaurantId": restaurant_id,
                    "name": name,
                }
            )
        except UniqueViolationError as exc:
            raise DuplicateFavoriteError("Restaurant is already in favorites") from exc
        return _to_restaurant_record(row)

    async def update_restaurant(
        self,
        favorite_id: int,
        user_id: int,
        *,
        name: str,
    ) -> FavoriteRestaurantRecord | None:
        await ensure_db_connected()
        existing = await db.favoriterestaurant.find_first(
            where={"id": favorite_id, "userId": user_id}
        )
        if existing is None:
            return None
        row = await db.favoriterestaurant.update(
            where={"id": favorite_id},
            data={"name": name},
        )
        return _to_restaurant_record(row) if row is not None else None

    async def delete_restaurant(self, favorite_id: int, user_id: int) -> bool:
        await ensure_db_connected()
        deleted = await db.favoriterestaurant.delete_many(
            where={"id": favorite_id, "userId": user_id}
        )
        return int(deleted) > 0

    async def list_dishes(self, user_id: int) -> list[FavoriteDishRecord]:
        await ensure_db_connected()
        rows = await db.favoritedish.find_many(
            where={"userId": user_id},
            order=[{"orderCount": "desc"}, {"lastOrderedAt": "desc"}, {"createdAt": "desc"}],
        )
        return [_to_dish_record(r) for r in rows]

    async def add_dish(
        self,
        user_id: int,
        *,
        provider: str,
        restaurant_id: str,
        item_id: str,
        name: str,
        price_paise: int,
    ) -> FavoriteDishRecord:
        await ensure_db_connected()
        count = await db.favoritedish.count(where={"userId": user_id})
        if count >= MAX_FAVORITES_PER_LIST:
            raise FavoriteLimitExceededError(
                f"Maximum of {MAX_FAVORITES_PER_LIST} favorite dishes reached"
            )
        try:
            row = await db.favoritedish.create(
                data={
                    "userId": user_id,
                    "provider": provider.upper(),
                    "restaurantId": restaurant_id,
                    "itemId": item_id,
                    "name": name,
                    "pricePaise": price_paise,
                    "orderCount": 0,
                    "lastOrderedAt": None,
                }
            )
        except UniqueViolationError as exc:
            raise DuplicateFavoriteError("Dish is already in favorites") from exc
        return _to_dish_record(row)

    async def update_dish(
        self,
        favorite_id: int,
        user_id: int,
        *,
        name: str | None = None,
        price_paise: int | None = None,
    ) -> FavoriteDishRecord | None:
        await ensure_db_connected()
        existing = await db.favoritedish.find_first(
            where={"id": favorite_id, "userId": user_id}
        )
        if existing is None:
            return None
        data: dict[str, object] = {}
        if name is not None:
            data["name"] = name
        if price_paise is not None:
            data["pricePaise"] = price_paise
        if not data:
            return _to_dish_record(existing)
        row = await db.favoritedish.update(where={"id": favorite_id}, data=data)
        return _to_dish_record(row) if row is not None else None

    async def delete_dish(self, favorite_id: int, user_id: int) -> bool:
        await ensure_db_connected()
        deleted = await db.favoritedish.delete_many(
            where={"id": favorite_id, "userId": user_id}
        )
        return int(deleted) > 0

    async def upsert_dishes_from_order(
        self,
        user_id: int,
        *,
        provider: str,
        restaurant_id: str,
        placed_at: datetime,
        items: list[tuple[str, str, int]],
    ) -> list[FavoriteDishRecord]:
        await ensure_db_connected()
        prov = provider.upper()
        results: list[FavoriteDishRecord] = []
        seen_items: set[str] = set()
        for item_id, name, price_paise in items:
            if item_id in seen_items:
                continue
            seen_items.add(item_id)
            existing = await db.favoritedish.find_first(
                where={
                    "userId": user_id,
                    "provider": prov,
                    "restaurantId": restaurant_id,
                    "itemId": item_id,
                }
            )
            if existing is not None:
                latest = existing.lastOrderedAt
                new_last = placed_at if latest is None or placed_at > latest else latest
                row = await db.favoritedish.update(
                    where={"id": existing.id},
                    data={
                        "name": name,
                        "pricePaise": price_paise,
                        "orderCount": int(existing.orderCount) + 1,
                        "lastOrderedAt": new_last,
                    },
                )
                if row is not None:
                    results.append(_to_dish_record(row))
            else:
                count = await db.favoritedish.count(where={"userId": user_id})
                if count >= MAX_FAVORITES_PER_LIST:
                    continue
                row = await db.favoritedish.create(
                    data={
                        "userId": user_id,
                        "provider": prov,
                        "restaurantId": restaurant_id,
                        "itemId": item_id,
                        "name": name,
                        "pricePaise": price_paise,
                        "orderCount": 1,
                        "lastOrderedAt": placed_at,
                    }
                )
                results.append(_to_dish_record(row))
        return results

    async def list_mood_dish_stats(self, user_id: int) -> list[MoodDishStatRecord]:
        await ensure_db_connected()
        rows = await db.query_raw(
            """
            SELECT provider::text AS provider,
                   restaurant_id,
                   item_id,
                   name,
                   mood_tag::text AS mood_tag,
                   order_count,
                   last_ordered_at
            FROM user_mood_dish_stats
            WHERE user_id = $1
            ORDER BY order_count DESC, last_ordered_at DESC
            LIMIT 50
            """,
            user_id,
        )
        return [
            MoodDishStatRecord(
                provider=str(r["provider"]),
                restaurant_id=str(r["restaurant_id"]),
                item_id=str(r["item_id"]),
                name=str(r["name"]),
                mood_tag=str(r["mood_tag"]).lower(),
                order_count=int(r["order_count"]),
                last_ordered_at=r.get("last_ordered_at"),
            )
            for r in rows
        ]

    async def delete_all_by_user(self, user_id: int) -> None:
        await ensure_db_connected()
        await db.favoriterestaurant.delete_many(where={"userId": user_id})
        await db.favoritedish.delete_many(where={"userId": user_id})


class InMemoryFavoriteRepository:
    """In-memory favorite repository for unit tests."""

    def __init__(self) -> None:
        self._restaurants: dict[int, FavoriteRestaurantRecord] = {}
        self._dishes: dict[int, FavoriteDishRecord] = {}
        self._next_restaurant_id = 1
        self._next_dish_id = 1

    async def list_restaurants(self, user_id: int) -> list[FavoriteRestaurantRecord]:
        items = [r for r in self._restaurants.values() if r.user_id == user_id]
        items.sort(key=lambda r: (r.created_at, r.id), reverse=True)
        return items

    async def add_restaurant(
        self,
        user_id: int,
        *,
        provider: str,
        restaurant_id: str,
        name: str,
    ) -> FavoriteRestaurantRecord:
        prov = provider.upper()
        user_items = [r for r in self._restaurants.values() if r.user_id == user_id]
        for r in user_items:
            if r.provider == prov and r.restaurant_id == restaurant_id:
                raise DuplicateFavoriteError("Restaurant is already in favorites")
        if len(user_items) >= MAX_FAVORITES_PER_LIST:
            raise FavoriteLimitExceededError(
                f"Maximum of {MAX_FAVORITES_PER_LIST} favorite restaurants reached"
            )
        rid = self._next_restaurant_id
        self._next_restaurant_id += 1
        rec = FavoriteRestaurantRecord(
            id=rid,
            user_id=user_id,
            provider=prov,
            restaurant_id=restaurant_id,
            name=name,
            created_at=datetime.now(UTC),
        )
        self._restaurants[rid] = rec
        return rec

    async def update_restaurant(
        self,
        favorite_id: int,
        user_id: int,
        *,
        name: str,
    ) -> FavoriteRestaurantRecord | None:
        rec = self._restaurants.get(favorite_id)
        if rec is None or rec.user_id != user_id:
            return None
        rec.name = name
        return rec

    async def delete_restaurant(self, favorite_id: int, user_id: int) -> bool:
        rec = self._restaurants.get(favorite_id)
        if rec is None or rec.user_id != user_id:
            return False
        del self._restaurants[favorite_id]
        return True

    async def list_dishes(self, user_id: int) -> list[FavoriteDishRecord]:
        items = [d for d in self._dishes.values() if d.user_id == user_id]
        items.sort(
            key=lambda d: (
                d.order_count,
                d.last_ordered_at or datetime.min.replace(tzinfo=UTC),
                d.created_at,
                d.id,
            ),
            reverse=True,
        )
        return items

    async def add_dish(
        self,
        user_id: int,
        *,
        provider: str,
        restaurant_id: str,
        item_id: str,
        name: str,
        price_paise: int,
    ) -> FavoriteDishRecord:
        prov = provider.upper()
        user_items = [d for d in self._dishes.values() if d.user_id == user_id]
        for d in user_items:
            if d.provider == prov and d.restaurant_id == restaurant_id and d.item_id == item_id:
                raise DuplicateFavoriteError("Dish is already in favorites")
        if len(user_items) >= MAX_FAVORITES_PER_LIST:
            raise FavoriteLimitExceededError(
                f"Maximum of {MAX_FAVORITES_PER_LIST} favorite dishes reached"
            )
        did = self._next_dish_id
        self._next_dish_id += 1
        rec = FavoriteDishRecord(
            id=did,
            user_id=user_id,
            provider=prov,
            restaurant_id=restaurant_id,
            item_id=item_id,
            name=name,
            price_paise=price_paise,
            last_ordered_at=None,
            order_count=0,
            created_at=datetime.now(UTC),
        )
        self._dishes[did] = rec
        return rec

    async def update_dish(
        self,
        favorite_id: int,
        user_id: int,
        *,
        name: str | None = None,
        price_paise: int | None = None,
    ) -> FavoriteDishRecord | None:
        rec = self._dishes.get(favorite_id)
        if rec is None or rec.user_id != user_id:
            return None
        if name is not None:
            rec.name = name
        if price_paise is not None:
            rec.price_paise = price_paise
        return rec

    async def delete_dish(self, favorite_id: int, user_id: int) -> bool:
        rec = self._dishes.get(favorite_id)
        if rec is None or rec.user_id != user_id:
            return False
        del self._dishes[favorite_id]
        return True

    async def upsert_dishes_from_order(
        self,
        user_id: int,
        *,
        provider: str,
        restaurant_id: str,
        placed_at: datetime,
        items: list[tuple[str, str, int]],
    ) -> list[FavoriteDishRecord]:
        prov = provider.upper()
        results: list[FavoriteDishRecord] = []
        seen_items: set[str] = set()
        for item_id, name, price_paise in items:
            if item_id in seen_items:
                continue
            seen_items.add(item_id)
            existing = next(
                (
                    d
                    for d in self._dishes.values()
                    if d.user_id == user_id
                    and d.provider == prov
                    and d.restaurant_id == restaurant_id
                    and d.item_id == item_id
                ),
                None,
            )
            if existing is not None:
                existing.name = name
                existing.price_paise = price_paise
                existing.order_count += 1
                if existing.last_ordered_at is None or placed_at > existing.last_ordered_at:
                    existing.last_ordered_at = placed_at
                results.append(existing)
            else:
                user_count = sum(1 for d in self._dishes.values() if d.user_id == user_id)
                if user_count >= MAX_FAVORITES_PER_LIST:
                    continue
                did = self._next_dish_id
                self._next_dish_id += 1
                rec = FavoriteDishRecord(
                    id=did,
                    user_id=user_id,
                    provider=prov,
                    restaurant_id=restaurant_id,
                    item_id=item_id,
                    name=name,
                    price_paise=price_paise,
                    last_ordered_at=placed_at,
                    order_count=1,
                    created_at=datetime.now(UTC),
                )
                self._dishes[did] = rec
                results.append(rec)
        return results

    async def list_mood_dish_stats(self, user_id: int) -> list[MoodDishStatRecord]:
        orders, _ = await get_order_repository().list_by_user(user_id, limit=500, offset=0)
        grouped: dict[tuple[str, str, str, str], dict[str, object]] = {}
        for order in orders:
            if order.status not in ("PLACED", "SIMULATED") or not order.mood_tags:
                continue
            for tag in order.mood_tags:
                for item in order.items:
                    key = (order.provider, order.restaurant_id, item.item_id, tag.lower())
                    entry = grouped.get(key)
                    if entry is None:
                        grouped[key] = {
                            "name": item.name,
                            "order_ids": {order.id},
                            "last_ordered_at": order.placed_at,
                        }
                    else:
                        order_ids = entry["order_ids"]
                        assert isinstance(order_ids, set)
                        order_ids.add(order.id)
                        entry["name"] = item.name
                        prev_ts = entry["last_ordered_at"]
                        if isinstance(prev_ts, datetime) and order.placed_at > prev_ts:
                            entry["last_ordered_at"] = order.placed_at
        stats = [
            MoodDishStatRecord(
                provider=k[0],
                restaurant_id=k[1],
                item_id=k[2],
                name=str(v["name"]),
                mood_tag=k[3],
                order_count=len(v["order_ids"]),  # type: ignore[arg-type]
                last_ordered_at=v["last_ordered_at"],  # type: ignore[arg-type]
            )
            for k, v in grouped.items()
        ]
        stats.sort(
            key=lambda s: (s.order_count, s.last_ordered_at or datetime.min.replace(tzinfo=UTC)),
            reverse=True,
        )
        return stats[:50]

    async def delete_all_by_user(self, user_id: int) -> None:
        for rid in [k for k, v in self._restaurants.items() if v.user_id == user_id]:
            del self._restaurants[rid]
        for did in [k for k, v in self._dishes.items() if v.user_id == user_id]:
            del self._dishes[did]

    def reset(self) -> None:
        """Clear all stored favorites."""
        self._restaurants.clear()
        self._dishes.clear()
        self._next_restaurant_id = 1
        self._next_dish_id = 1


favorite_repo: FavoriteRepository = PrismaFavoriteRepository()


def set_favorite_repository(repo: FavoriteRepository) -> None:
    """Swap the active favorite repository (used by tests)."""
    global favorite_repo
    favorite_repo = repo


def get_favorite_repository() -> FavoriteRepository:
    """Return the active favorite repository."""
    return favorite_repo
