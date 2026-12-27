"""Favorites, taste-data wipe, and order-derived favorite services."""

from dataclasses import dataclass

from app.db.repositories.favorites import (
    FavoriteDishRecord,
    FavoriteRestaurantRecord,
    MoodDishStatRecord,
    get_favorite_repository,
)
from app.db.repositories.orders import get_order_repository
from app.db.repositories.preferences import PreferenceRecord, get_preference_repository
from app.services.header_insight import invalidate_header_insight_cache


class VerifiedOrderNotFoundError(Exception):
    """Raised when an order does not exist, is not owned by user, or is not completed."""


@dataclass
class CompactAgentProfile:
    """Compact structured taste profile for the voice agent (no PII or tokens)."""

    user_id: int
    preferences: PreferenceRecord
    favorite_restaurants: list[FavoriteRestaurantRecord]
    favorite_dishes: list[FavoriteDishRecord]
    mood_dishes: list[MoodDishStatRecord]


async def list_favorite_restaurants(user_id: int) -> list[FavoriteRestaurantRecord]:
    """Return user's favorite restaurants."""
    return await get_favorite_repository().list_restaurants(user_id)


async def add_favorite_restaurant(
    user_id: int,
    *,
    provider: str,
    restaurant_id: str,
    name: str,
) -> FavoriteRestaurantRecord:
    """Add a favorite restaurant for user_id."""
    return await get_favorite_repository().add_restaurant(
        user_id,
        provider=provider,
        restaurant_id=restaurant_id,
        name=name,
    )


async def update_favorite_restaurant(
    favorite_id: int,
    user_id: int,
    *,
    name: str,
) -> FavoriteRestaurantRecord | None:
    """Rename an owned favorite restaurant."""
    return await get_favorite_repository().update_restaurant(
        favorite_id, user_id, name=name
    )


async def delete_favorite_restaurant(favorite_id: int, user_id: int) -> bool:
    """Delete an owned favorite restaurant."""
    return await get_favorite_repository().delete_restaurant(favorite_id, user_id)


async def list_favorite_dishes(user_id: int) -> list[FavoriteDishRecord]:
    """Return user's favorite dishes."""
    return await get_favorite_repository().list_dishes(user_id)


async def add_favorite_dish(
    user_id: int,
    *,
    provider: str,
    restaurant_id: str,
    item_id: str,
    name: str,
    price_paise: int,
) -> FavoriteDishRecord:
    """Add a manual favorite dish (order_count starts at 0)."""
    return await get_favorite_repository().add_dish(
        user_id,
        provider=provider,
        restaurant_id=restaurant_id,
        item_id=item_id,
        name=name,
        price_paise=price_paise,
    )


async def update_favorite_dish(
    favorite_id: int,
    user_id: int,
    *,
    name: str | None = None,
    price_paise: int | None = None,
) -> FavoriteDishRecord | None:
    """Update snapshot fields of an owned favorite dish."""
    return await get_favorite_repository().update_dish(
        favorite_id,
        user_id,
        name=name,
        price_paise=price_paise,
    )


async def delete_favorite_dish(favorite_id: int, user_id: int) -> bool:
    """Delete an owned favorite dish."""
    return await get_favorite_repository().delete_dish(favorite_id, user_id)


async def derive_favorites_from_verified_order(
    user_id: int,
    order_id: int,
) -> list[FavoriteDishRecord]:
    """Update favorite dish counts/snapshots strictly from a persisted order."""
    order = await get_order_repository().get_by_id_for_user(user_id, order_id)
    if order is None or order.status not in ("PLACED", "SIMULATED"):
        raise VerifiedOrderNotFoundError(
            "Verified completed order not found for user"
        )
    if not order.items:
        return []
    dishes = await get_favorite_repository().upsert_dishes_from_order(
        user_id,
        provider=order.provider,
        restaurant_id=order.restaurant_id,
        placed_at=order.placed_at,
        items=[(item.item_id, item.name, item.price_paise) for item in order.items],
    )
    for dish in dishes:
        dish.restaurant_name = order.restaurant_name
    return dishes


async def get_compact_agent_profile(user_id: int) -> CompactAgentProfile:
    """Return compact structured taste profile for the agent."""
    pref = await get_preference_repository().get_by_user(user_id)
    if pref is None:
        pref = PreferenceRecord(user_id=user_id)
    fav_repo = get_favorite_repository()
    restaurants = (await fav_repo.list_restaurants(user_id))[:10]
    dishes = (await fav_repo.list_dishes(user_id))[:10]
    if dishes:
        needed_keys = {(dish.provider.upper(), dish.restaurant_id) for dish in dishes}
        order_rest_names: dict[tuple[str, str], str] = {}
        order_repo = get_order_repository()
        cursor = None
        while len(order_rest_names) < len(needed_keys):
            page, has_more = await order_repo.list_by_user_cursor(
                user_id,
                limit=50,
                cursor=cursor,
            )
            if not page:
                break
            for order in page:
                key = (order.provider.upper(), order.restaurant_id)
                if key in needed_keys and key not in order_rest_names and order.restaurant_name:
                    order_rest_names[key] = order.restaurant_name
            if not has_more:
                break
            last = page[-1]
            cursor = (last.placed_at, last.id)
        for dish in dishes:
            dish.restaurant_name = order_rest_names.get((dish.provider.upper(), dish.restaurant_id))
    mood_dishes = (await fav_repo.list_mood_dish_stats(user_id))[:15]
    return CompactAgentProfile(
        user_id=user_id,
        preferences=pref,
        favorite_restaurants=restaurants,
        favorite_dishes=dishes,
        mood_dishes=mood_dishes,
    )


async def wipe_user_taste_data(user_id: int) -> None:
    """Delete all preferences, favorite restaurants/dishes, and order mood tags for user_id."""
    await get_preference_repository().delete_by_user(user_id)
    await get_favorite_repository().delete_all_by_user(user_id)
    await get_order_repository().clear_mood_tags_by_user(user_id)
    invalidate_header_insight_cache(user_id)
