"""Internal backend HTTP helpers for order persistence and user preferences."""

import asyncio
import logging
import math
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from env import _warn_once
from limits import AgentLimitsConfig, get_shared_http_client
from memory import ALLOWED_CUISINES, StructuredMemory, format_memory_for_prompt
from recommender import (
    ALLOWED_MOOD_TAGS,
    FavoriteDishRef,
    FavoriteRestaurantRef,
    MoodDishRef,
    TasteProfile,
)
from untrusted import sanitize_untrusted_text, wrap_untrusted_text

logger = logging.getLogger("speak2eat.agent")

ORDER_PERSIST_FAILED_SPEECH = (
    "Your practice order was placed, but I couldn't save it to your history."
)
MAX_RETRY_AFTER_SECONDS = 2.0
_DEFAULT_RETRY_DELAY_SECONDS = 0.25


def parse_numeric_user_id(user_id: str) -> int | None:
    """Parse a positive integer user ID from either '123' or 'user-123'."""
    if not isinstance(user_id, str):
        return None
    raw = user_id.removeprefix("user-")
    if not (raw.isascii() and raw.isdigit()):
        return None
    numeric_id = int(raw)
    return numeric_id if numeric_id > 0 else None


def _parse_retry_after(raw: str | None) -> float:
    """Parse numeric or HTTP-date Retry-After header, capped at MAX_RETRY_AFTER_SECONDS."""
    if not raw or not raw.strip():
        return _DEFAULT_RETRY_DELAY_SECONDS
    text = raw.strip()
    try:
        val = float(text)
        if not math.isfinite(val) or val < 0:
            return _DEFAULT_RETRY_DELAY_SECONDS
        return min(val, MAX_RETRY_AFTER_SECONDS)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        delta = (dt - datetime.now(UTC)).total_seconds()
        if not math.isfinite(delta) or delta < 0:
            return _DEFAULT_RETRY_DELAY_SECONDS
        return min(delta, MAX_RETRY_AFTER_SECONDS)
    except (TypeError, ValueError, OverflowError):
        return _DEFAULT_RETRY_DELAY_SECONDS


def _serialize_placed_at_iso(raw: object) -> str | None:
    """Serialize a timezone-aware datetime or ISO string to UTC ISO-8601; reject naive/invalid."""
    if isinstance(raw, datetime):
        dt = raw
    elif isinstance(raw, str):
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(UTC).isoformat()


def build_order_persist_payload(
    *,
    user_id: int,
    idempotency_key: str,
    gate_result: Any,
    mood_tag: str | None = None,
) -> dict[str, Any] | None:
    """Build a verified POST /api/internal/orders payload from OrderResult and placed_cart.

    Returns None without fabricating defaults if any required field is missing,
    wrongly typed, naive, or fails the local total reconciliation check.
    """
    cart = getattr(gate_result, "placed_cart", None)
    if not isinstance(cart, dict):
        return None

    provider_raw = cart.get("provider")
    rest_id = cart.get("restaurant_id")
    rest_name = cart.get("restaurant_name")
    raw_items = cart.get("items")
    fees_raw = cart.get("fees_paise")
    total_raw = getattr(gate_result, "total_paise", None)
    order_ref = getattr(gate_result, "order_ref", None)
    placed_at_iso = _serialize_placed_at_iso(getattr(gate_result, "placed_at", None))

    if (
        not isinstance(provider_raw, str)
        or provider_raw.upper() not in {"SWIGGY", "ZOMATO"}
        or not isinstance(rest_id, str)
        or not rest_id.strip()
        or not isinstance(rest_name, str)
        or not rest_name.strip()
        or not isinstance(raw_items, list)
        or not raw_items
        or isinstance(fees_raw, bool)
        or not isinstance(fees_raw, int)
        or fees_raw < 0
        or isinstance(total_raw, bool)
        or not isinstance(total_raw, int)
        or total_raw < 0
        or not isinstance(order_ref, str)
        or not order_ref.strip()
        or not idempotency_key.strip()
        or placed_at_iso is None
    ):
        return None

    items: list[dict[str, Any]] = []
    items_sum = 0
    for item in raw_items:
        if not isinstance(item, dict):
            return None
        iid = item.get("id")
        name = item.get("name")
        qty = item.get("quantity")
        price = item.get("price_paise")
        if (
            not isinstance(iid, str)
            or not iid.strip()
            or not isinstance(name, str)
            or not name.strip()
            or isinstance(qty, bool)
            or not isinstance(qty, int)
            or qty <= 0
            or isinstance(price, bool)
            or not isinstance(price, int)
            or price < 0
        ):
            return None
        items_sum += price * qty
        items.append(
            {
                "item_id": iid,
                "name": name,
                "quantity": qty,
                "price_paise": price,
            }
        )

    if items_sum + fees_raw != total_raw:
        return None

    payload: dict[str, Any] = {
        "user_id": user_id,
        "provider": provider_raw.upper(),
        "provider_order_ref": order_ref,
        "idempotency_key": idempotency_key,
        "status": "SIMULATED",
        "total_paise": total_raw,
        "fees_paise": fees_raw,
        "restaurant_id": rest_id,
        "restaurant_name": rest_name,
        "placed_at": placed_at_iso,
        "items": items,
    }
    if isinstance(mood_tag, str) and mood_tag.strip().lower() in {
        "comfort",
        "light",
        "spicy_craving",
        "celebrate",
        "quick",
        "healthy",
    }:
        payload["mood_tag"] = mood_tag.strip().upper()
    return payload


async def _persist_placed_order(
    *,
    user_id: str,
    ordering_mode: str,
    idempotency_key: str,
    gate_result: Any,
    placed_cart_snapshot: dict[str, Any] | None = None,
    mood_tag: str | None = None,
    http_client: httpx.AsyncClient | None = None,
    out_order_id: list[int] | None = None,
) -> bool:
    """Persist a simulated order to POST /api/internal/orders (never logs secrets or PII)."""
    if ordering_mode != "simulated":
        return False
    numeric_user_id = parse_numeric_user_id(user_id)
    if numeric_user_id is None:
        return False
    if placed_cart_snapshot is not None and getattr(gate_result, "placed_cart", None) is None:
        gate_result.placed_cart = placed_cart_snapshot
    limits_cfg = AgentLimitsConfig.from_env()
    secret = limits_cfg.agent_secret.get_secret_value()
    if not secret:
        _warn_once(
            "agent_internal_secret_persist_empty",
            "AGENT_INTERNAL_SECRET is empty; skipping order persist.",
        )
        return False

    payload = build_order_persist_payload(
        user_id=numeric_user_id,
        idempotency_key=idempotency_key,
        gate_result=gate_result,
        mood_tag=mood_tag,
    )
    order_ref = getattr(gate_result, "order_ref", None)
    if payload is None:
        logger.warning("Order persist skipped: invalid cart/result order_ref=%s", order_ref)
        return False

    client = http_client or get_shared_http_client()
    for attempt in range(2):
        try:
            resp = await client.post(
                f"{limits_cfg.backend_url}/api/internal/orders",
                json=payload,
                headers={"X-Agent-Secret": secret},
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            if attempt == 0:
                await asyncio.sleep(_DEFAULT_RETRY_DELAY_SECONDS)
                continue
            logger.warning(
                "Order persist failed=%s order_ref=%s",
                type(exc).__name__,
                order_ref,
            )
            return False

        if resp.status_code in (200, 201):
            if out_order_id is not None:
                try:
                    body = resp.json()
                    oid = body.get("id") if isinstance(body, dict) else None
                    if isinstance(oid, int) and not isinstance(oid, bool) and oid > 0:
                        out_order_id.append(oid)
                except Exception as exc:  # noqa: BLE001
                    logger.debug("Order response id parse skipped: %s", type(exc).__name__)
            return True
        if resp.status_code == 409:
            logger.warning("Order persist conflict status=409 order_ref=%s", order_ref)
            return False
        if resp.status_code == 503 or resp.status_code >= 500:
            if attempt == 0:
                await asyncio.sleep(_parse_retry_after(resp.headers.get("Retry-After")))
                continue
            logger.warning(
                "Order persist failed status=%d order_ref=%s",
                resp.status_code,
                order_ref,
            )
            return False
        logger.warning(
            "Order persist rejected status=%d order_ref=%s",
            resp.status_code,
            order_ref,
        )
        return False
    return False


async def derive_post_order_favorites(
    *,
    user_id: str,
    order_id: int,
    http_client: httpx.AsyncClient | None = None,
) -> bool:
    """Update favorite dish counts from a verified persisted order (one background call, no free text)."""
    numeric_user_id = parse_numeric_user_id(user_id)
    if numeric_user_id is None or isinstance(order_id, bool) or order_id <= 0:
        return False
    limits_cfg = AgentLimitsConfig.from_env()
    secret = limits_cfg.agent_secret.get_secret_value()
    if not secret:
        return False
    client = http_client or get_shared_http_client()
    try:
        resp = await client.post(
            f"{limits_cfg.backend_url}/api/internal/favorites/from-order",
            json={"user_id": numeric_user_id, "order_id": order_id},
            headers={"X-Agent-Secret": secret},
        )
        return resp.status_code in (200, 201)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Post-order favorites update failed: %s", type(exc).__name__)
        return False


_ALLOWED_DIETS = frozenset({"veg", "non_veg", "eggetarian", "vegan", "jain"})
_ALLOWED_SPICE = frozenset({"mild", "medium", "spicy", "extra_spicy"})
_ALLOWED_ALLERGIES = frozenset(
    {
        "peanuts",
        "tree_nuts",
        "dairy",
        "eggs",
        "gluten",
        "soy",
        "fish",
        "shellfish",
        "sesame",
        "mustard",
        "sulfites",
    }
)
_MAX_BUDGET_PAISE = 5_000_000


def _sanitize_profile_name(raw: object, *, field: str, max_length: int = 60) -> str:
    if not isinstance(raw, str):
        return ""
    cleaned, _ = sanitize_untrusted_text(raw, field=field, max_length=max_length)
    return cleaned


def parse_compact_taste_profile(data: dict[str, Any]) -> TasteProfile:
    """Parse GET /api/internal/taste-profile/{user_id} JSON into a validated TasteProfile."""
    raw_prefs = data.get("preferences") if isinstance(data.get("preferences"), dict) else {}

    raw_diet = str(raw_prefs.get("diet") or "").strip().lower()
    diet = raw_diet if raw_diet in _ALLOWED_DIETS else None

    raw_spice = str(raw_prefs.get("spice_level") or "").strip().lower()
    spice_level = raw_spice if raw_spice in _ALLOWED_SPICE else None

    cuisines = tuple(
        c
        for c in (str(x).strip().lower() for x in (raw_prefs.get("cuisines") or []))
        if c in ALLOWED_CUISINES
    )[:5]
    allergies = tuple(
        a
        for a in (str(x).strip().lower() for x in (raw_prefs.get("allergies") or []))
        if a in _ALLOWED_ALLERGIES
    )[:10]

    dislikes_list: list[str] = []
    for raw_d in (raw_prefs.get("dislikes") or [])[:8]:
        if isinstance(raw_d, str):
            cleaned, flagged = sanitize_untrusted_text(raw_d, field="dislikes", max_length=30)
            norm = cleaned.lower().strip()
            if not flagged and norm and norm not in dislikes_list:
                dislikes_list.append(norm)

    b_min = raw_prefs.get("budget_min_paise")
    b_max = raw_prefs.get("budget_max_paise")
    budget_min = (
        b_min
        if isinstance(b_min, int) and not isinstance(b_min, bool) and 0 <= b_min <= _MAX_BUDGET_PAISE
        else None
    )
    budget_max = (
        b_max
        if isinstance(b_max, int) and not isinstance(b_max, bool) and 0 <= b_max <= _MAX_BUDGET_PAISE
        else None
    )

    fav_restaurants: list[FavoriteRestaurantRef] = []
    for r in (data.get("favorite_restaurants") or [])[:5]:
        if not isinstance(r, dict):
            continue
        rid = str(r.get("restaurant_id") or "").strip()
        name = _sanitize_profile_name(r.get("name"), field="restaurant_name")
        if rid and name:
            fav_restaurants.append(
                FavoriteRestaurantRef(
                    provider=str(r.get("provider") or "SWIGGY").upper(),
                    restaurant_id=rid,
                    name=name,
                )
            )

    fav_dishes: list[FavoriteDishRef] = []
    for d in (data.get("favorite_dishes") or [])[:5]:
        if not isinstance(d, dict):
            continue
        iid = str(d.get("item_id") or "").strip()
        rid = str(d.get("restaurant_id") or "").strip()
        name = _sanitize_profile_name(d.get("name"), field="dish_name")
        rest_name = _sanitize_profile_name(d.get("restaurant_name"), field="restaurant_name") or None
        if iid and name:
            price = d.get("price_paise")
            count = d.get("order_count")
            fav_dishes.append(
                FavoriteDishRef(
                    provider=str(d.get("provider") or "SWIGGY").upper(),
                    restaurant_id=rid,
                    item_id=iid,
                    name=name,
                    restaurant_name=rest_name,
                    price_paise=price if isinstance(price, int) and price >= 0 else 0,
                    order_count=count if isinstance(count, int) and count >= 0 else 0,
                    last_ordered_at=str(d.get("last_ordered_at")) if d.get("last_ordered_at") else None,
                )
            )

    mood_dishes: list[MoodDishRef] = []
    for m in (data.get("mood_dishes") or [])[:5]:
        if not isinstance(m, dict):
            continue
        iid = str(m.get("item_id") or "").strip()
        rid = str(m.get("restaurant_id") or "").strip()
        name = _sanitize_profile_name(m.get("name"), field="dish_name")
        mood_tag = str(m.get("mood_tag") or "").strip().lower()
        if iid and name and mood_tag in ALLOWED_MOOD_TAGS:
            count = m.get("order_count")
            mood_dishes.append(
                MoodDishRef(
                    provider=str(m.get("provider") or "SWIGGY").upper(),
                    restaurant_id=rid,
                    item_id=iid,
                    name=name,
                    mood_tag=mood_tag,
                    order_count=count if isinstance(count, int) and count >= 1 else 1,
                )
            )

    raw_uid = data.get("user_id")
    uid = raw_uid if isinstance(raw_uid, int) and not isinstance(raw_uid, bool) else None
    return TasteProfile(
        user_id=uid,
        cuisines=cuisines,
        spice_level=spice_level,
        diet=diet,
        allergies=allergies,
        budget_min_paise=budget_min,
        budget_max_paise=budget_max,
        dislikes=tuple(dislikes_list),
        favorite_restaurants=tuple(fav_restaurants),
        favorite_dishes=tuple(fav_dishes),
        mood_dishes=tuple(mood_dishes),
    )


def format_taste_profile_for_prompt(profile: TasteProfile) -> str:
    """Render a compact typed TasteProfile block wrapped with wrap_untrusted_text."""
    parts: list[str] = []
    if profile.diet:
        parts.append(f"diet={profile.diet}")
    if profile.spice_level:
        parts.append(f"spice={profile.spice_level}")
    if profile.allergies:
        parts.append(f"allergies={', '.join(profile.allergies)}")
    if profile.budget_min_paise is not None or profile.budget_max_paise is not None:
        lo = profile.budget_min_paise // 100 if profile.budget_min_paise is not None else 0
        hi = str(profile.budget_max_paise // 100) if profile.budget_max_paise is not None else "any"
        parts.append(f"budget_inr={lo}-{hi}")
    if profile.cuisines:
        parts.append(f"cuisines={', '.join(profile.cuisines)}")
    if profile.dislikes:
        parts.append(f"dislikes={', '.join(profile.dislikes)}")
    if profile.favorite_restaurants:
        rests = ", ".join(f"{r.name} [{r.restaurant_id}]" for r in profile.favorite_restaurants)
        parts.append(f"fav_restaurants={rests}")
    if profile.favorite_dishes:
        dishes = ", ".join(
            f"{d.name} [{d.item_id}] from {d.restaurant_name or 'unknown'} (x{d.order_count})"
            for d in profile.favorite_dishes
        )
        parts.append(f"fav_dishes={dishes}")
    if profile.mood_dishes:
        moods = ", ".join(
            f"{m.mood_tag}:{m.name} (x{m.order_count})" for m in profile.mood_dishes
        )
        parts.append(f"mood_links={moods}")
    if not parts:
        return ""
    return wrap_untrusted_text("; ".join(parts), field="taste_profile", max_length=900)


async def load_taste_profile_for_session(
    user_id: str,
    limits_config: AgentLimitsConfig,
    *,
    http_client: httpx.AsyncClient | None = None,
    timeout_seconds: float = 1.5,
    retries: int = 1,
) -> tuple[TasteProfile, str | None, bool]:
    """Fetch compact taste profile with a short timeout.

    Returns `(profile, prompt_block, loaded)`.
    When `loaded` is False, callers must fail closed (do not assume empty preferences).
    """
    numeric_user_id = parse_numeric_user_id(user_id)
    if numeric_user_id is None:
        logger.warning("Taste profile load skipped: invalid user_id=%r", user_id)
        return TasteProfile(), None, False
    secret = limits_config.agent_secret.get_secret_value()
    if not secret:
        logger.warning("Taste profile load skipped: AGENT_INTERNAL_SECRET is empty")
        return TasteProfile(), None, False

    client = http_client or get_shared_http_client()
    attempts = max(1, 1 + retries)
    for attempt in range(attempts):
        try:
            resp = await client.get(
                f"{limits_config.backend_url}/api/internal/taste-profile/{numeric_user_id}",
                headers={"X-Agent-Secret": secret},
                timeout=timeout_seconds,
            )
            if resp.status_code != 200:
                logger.warning(
                    "Taste profile load failed status=%d attempt=%d",
                    resp.status_code,
                    attempt + 1,
                )
                if resp.status_code >= 500 and attempt + 1 < attempts:
                    await asyncio.sleep(0.1)
                    continue
                return TasteProfile(), None, False
            data = resp.json()
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Taste profile load error=%s attempt=%d",
                type(exc).__name__,
                attempt + 1,
            )
            if attempt + 1 < attempts:
                await asyncio.sleep(0.1)
                continue
            return TasteProfile(), None, False
        if not isinstance(data, dict):
            logger.warning("Taste profile load returned non-object payload")
            return TasteProfile(), None, False
        profile = parse_compact_taste_profile(data)
        prompt_block = format_taste_profile_for_prompt(profile)
        return profile, (prompt_block or None), True
    return TasteProfile(), None, False


async def _load_user_preferences_context(
    user_id: str,
    limits_config: AgentLimitsConfig,
) -> str | None:
    """Fetch saved user preferences from the backend and format safely for the prompt."""
    numeric_user_id = parse_numeric_user_id(user_id)
    if numeric_user_id is None:
        return None
    try:
        client = get_shared_http_client()
        resp = await client.get(
            f"{limits_config.backend_url}/api/internal/preferences/{numeric_user_id}",
            headers={"X-Agent-Secret": limits_config.agent_secret.get_secret_value()},
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(data, dict):
        return None
    try:
        mem = StructuredMemory.model_validate(
            {
                "cuisines": data.get("cuisines") or [],
                "spice_level": data.get("spice_level"),
                "diet": data.get("diet"),
                "dislikes": data.get("dislikes") or [],
            }
        )
    except Exception:  # noqa: BLE001
        return None
    formatted = format_memory_for_prompt(mem)
    return formatted or None


HISTORY_UNAVAILABLE_MESSAGE = "I can't check your history right now."


async def fetch_last_order(
    user_id: str,
    *,
    limits_config: AgentLimitsConfig | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any] | None:
    """Fetch GET /api/internal/last-order/{user_id}.

    Returns `{"order": dict | None}` on 200 OK, or `None` on lookup failure.
    """
    numeric_user_id = parse_numeric_user_id(user_id)
    if numeric_user_id is None:
        return None
    cfg = limits_config or AgentLimitsConfig.from_env()
    secret = cfg.agent_secret.get_secret_value()
    if not secret:
        return None
    try:
        client = http_client or get_shared_http_client()
        resp = await client.get(
            f"{cfg.backend_url}/api/internal/last-order/{numeric_user_id}",
            headers={"X-Agent-Secret": secret},
        )
        if resp.status_code != 200:
            logger.warning("Last order fetch failed status=%d", resp.status_code)
            return None
        data = resp.json()
        if data is None:
            return {"order": None}
        return {"order": data} if isinstance(data, dict) else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("Last order fetch failed: %s", type(exc).__name__)
        return None


async def fetch_usual_order(
    user_id: str,
    *,
    restaurant_id: str | None = None,
    restaurant_name: str | None = None,
    limits_config: AgentLimitsConfig | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any] | None:
    """Fetch GET /api/internal/usual/{user_id}; returns None on failure (fail-soft)."""
    numeric_user_id = parse_numeric_user_id(user_id)
    if numeric_user_id is None:
        return None
    cfg = limits_config or AgentLimitsConfig.from_env()
    secret = cfg.agent_secret.get_secret_value()
    if not secret:
        return None
    params: dict[str, str] = {}
    if restaurant_id and restaurant_id.strip():
        params["restaurant_id"] = restaurant_id.strip()
    if restaurant_name and restaurant_name.strip():
        params["restaurant_name"] = restaurant_name.strip()
    try:
        client = http_client or get_shared_http_client()
        resp = await client.get(
            f"{cfg.backend_url}/api/internal/usual/{numeric_user_id}",
            params=params or None,
            headers={"X-Agent-Secret": secret},
        )
        if resp.status_code != 200:
            logger.warning("Usual order fetch failed status=%d", resp.status_code)
            return None
        data = resp.json()
        return data if isinstance(data, dict) else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("Usual order fetch failed: %s", type(exc).__name__)
        return None


async def fetch_past_orders(
    user_id: str,
    *,
    limit: int = 5,
    restaurant_id: str | None = None,
    limits_config: AgentLimitsConfig | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]] | None:
    """Fetch GET /api/internal/past-orders/{user_id}; returns None on failure (fail-soft)."""
    numeric_user_id = parse_numeric_user_id(user_id)
    if numeric_user_id is None:
        return None
    cfg = limits_config or AgentLimitsConfig.from_env()
    secret = cfg.agent_secret.get_secret_value()
    if not secret:
        return None
    params: dict[str, str | int] = {"limit": max(1, min(limit, 100))}
    if restaurant_id and restaurant_id.strip():
        params["restaurant_id"] = restaurant_id.strip()
    try:
        client = http_client or get_shared_http_client()
        resp = await client.get(
            f"{cfg.backend_url}/api/internal/past-orders/{numeric_user_id}",
            params=params,
            headers={"X-Agent-Secret": secret},
        )
        if resp.status_code != 200:
            logger.warning("Past orders fetch failed status=%d", resp.status_code)
            return None
        data = resp.json()
        return data if isinstance(data, list) else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("Past orders fetch failed: %s", type(exc).__name__)
        return None


async def fetch_item_pairings(
    user_id: str,
    *,
    item_id: str,
    restaurant_id: str | None = None,
    limits_config: AgentLimitsConfig | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]] | None:
    """Fetch GET /api/internal/pairings/{user_id}; returns None on failure (fail-soft)."""
    numeric_user_id = parse_numeric_user_id(user_id)
    if numeric_user_id is None or not item_id.strip():
        return None
    cfg = limits_config or AgentLimitsConfig.from_env()
    secret = cfg.agent_secret.get_secret_value()
    if not secret:
        return None
    params: dict[str, str] = {"item_id": item_id.strip()}
    if restaurant_id and restaurant_id.strip():
        params["restaurant_id"] = restaurant_id.strip()
    try:
        client = http_client or get_shared_http_client()
        resp = await client.get(
            f"{cfg.backend_url}/api/internal/pairings/{numeric_user_id}",
            params=params,
            headers={"X-Agent-Secret": secret},
        )
        if resp.status_code != 200:
            logger.warning("Pairings fetch failed status=%d", resp.status_code)
            return None
        data = resp.json()
        return data if isinstance(data, list) else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("Pairings fetch failed: %s", type(exc).__name__)
        return None
