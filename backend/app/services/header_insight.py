"""Dynamic rotating header insight computation, placeholder-only LLM wording, and caching."""

from __future__ import annotations

import json
import logging
import re
import time
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from typing import Any, Literal

import httpx
import redis

from app.db.repositories.favorites import get_favorite_repository
from app.db.repositories.orders import OrderRecord, get_order_repository
from app.db.repositories.preferences import PreferenceRecord, get_preference_repository
from app.security.budget import daily_budget_store
from app.security.rate_limit import (
    _is_dev_env,
    _warn_redis_fallback,
    create_redis_client,
)
from app.services.menu_provider import MenuDish, get_menu_provider
from app.settings import settings

logger = logging.getLogger("speak2eat.header_insight")

IST = timezone(timedelta(hours=5, minutes=30), name="IST")
TimeSlot = Literal["morning", "afternoon", "evening_snack", "night"]
CardKind = Literal["fact", "recommendation"]

_OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"
_PLACEHOLDER_RE = re.compile(r"\{([a-z_]+)\}")
_DIGIT_RE = re.compile(r"\d")
_MAX_TEMPLATE_LEN = 120

_ALLERGY_ALIASES: dict[str, str] = {
    "peanut": "peanuts",
    "peanuts": "peanuts",
    "tree_nut": "tree_nuts",
    "tree_nuts": "tree_nuts",
    "dairy": "dairy",
    "milk": "dairy",
    "egg": "eggs",
    "eggs": "eggs",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "fish": "fish",
    "shellfish": "shellfish",
    "sesame": "sesame",
    "mustard": "mustard",
    "sulfite": "sulfites",
    "sulfites": "sulfites",
}

_SLOT_COURSES: dict[TimeSlot, frozenset[str]] = {
    "morning": frozenset({"breakfast"}),
    "afternoon": frozenset({"main", "rice"}),
    "evening_snack": frozenset({"snack", "beverages"}),
    "night": frozenset({"main", "rice"}),
}

_SLOT_LABELS: dict[TimeSlot, str] = {
    "morning": "morning",
    "afternoon": "lunch",
    "evening_snack": "evening",
    "night": "tonight",
}


@dataclass(frozen=True)
class InsightCardView:
    """Rendered card text for one rotating header card."""

    kind: CardKind
    badge: str
    line1: str
    line2: str
    highlight: str


@dataclass(frozen=True)
class HeaderInsightResult:
    """Response payload for GET /api/me/header-insight."""

    time_slot: TimeSlot
    has_history: bool
    source: Literal["llm", "template", "welcome"]
    cards: list[InsightCardView]


@dataclass(frozen=True)
class _CardSpec:
    """Internal candidate card before placeholder fill or LLM wording."""

    card_id: str
    kind: CardKind
    fact_type: str
    values: dict[str, str]
    line1_tpl: str
    line2_tpl: str
    highlight_tpl: str


def get_ist_time_slot(now: datetime | None = None) -> TimeSlot:
    """Return the IST time slot: morning (05-11), afternoon (11-16), evening_snack (16-19), night (19-05)."""
    local = (now or datetime.now(UTC)).astimezone(IST)
    hour = local.hour
    if 5 <= hour < 11:
        return "morning"
    if 11 <= hour < 16:
        return "afternoon"
    if 16 <= hour < 19:
        return "evening_snack"
    return "night"


def _ist_date_key(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).astimezone(IST).strftime("%Y-%m-%d")


def _prev_month(year: int, month: int) -> tuple[int, int]:
    if month == 1:
        return year - 1, 12
    return year, month - 1


def _normalize_allergy(value: str) -> str:
    cleaned = value.strip().lower().replace("-", "_").replace(" ", "_")
    return _ALLERGY_ALIASES.get(cleaned, cleaned)


def is_dish_safe_for_preferences(dish: MenuDish, pref: PreferenceRecord) -> bool:
    """Enforce diet, allergy, and dislike rules.

    Drops dishes with unknown diet or allergen metadata when the user has a
    corresponding restriction so safety checks never fail open.
    """
    user_diet = pref.diet.strip().lower() if pref.diet else None
    user_allergies = {_normalize_allergy(a) for a in (pref.allergies or []) if a.strip()}
    user_dislikes = [d.strip().lower() for d in (pref.dislikes or []) if d.strip()]

    lowered_name = dish.name.lower()
    if any(dislike in lowered_name for dislike in user_dislikes):
        return False

    if user_diet and user_diet != "non_veg":
        dish_diet = dish.diet.strip().lower() if dish.diet else None
        if dish_diet is None:
            return False
        if user_diet == "veg" and dish_diet != "veg":
            return False
        if user_diet == "eggetarian" and dish_diet not in {"veg", "eggetarian"}:
            return False
        if user_diet == "vegan" and dish.vegan is not True:
            return False
        if user_diet == "jain" and dish.jain is not True:
            return False

    if user_allergies:
        if dish.allergens is None:
            return False
        dish_allergens = {_normalize_allergy(a) for a in dish.allergens}
        if dish_allergens & user_allergies:
            return False

    return True


def _validate_placeholder_text(text: object, allowed_placeholders: set[str]) -> str | None:
    """Accept only short strings with zero digits and only approved {placeholder} tokens."""
    if not isinstance(text, str):
        return None
    cleaned = text.strip()
    if not cleaned or len(cleaned) > _MAX_TEMPLATE_LEN:
        return None
    if _DIGIT_RE.search(cleaned):
        return None

    stripped_placeholders = _PLACEHOLDER_RE.sub("", cleaned)
    if "{" in stripped_placeholders or "}" in stripped_placeholders:
        return None

    used = set(_PLACEHOLDER_RE.findall(cleaned))
    if not used.issubset(allowed_placeholders):
        return None
    return cleaned


def validate_llm_template_payload(
    raw: object,
    allowed_placeholders: set[str],
) -> tuple[str, str, str] | None:
    """Validate {"line1", "line2", "highlight"} placeholder templates from the LLM."""
    if not isinstance(raw, dict):
        return None
    line1 = _validate_placeholder_text(raw.get("line1"), allowed_placeholders)
    line2 = _validate_placeholder_text(raw.get("line2"), allowed_placeholders)
    highlight = _validate_placeholder_text(raw.get("highlight"), allowed_placeholders)
    if line1 is None or line2 is None or highlight is None:
        return None
    return line1, line2, highlight


def _fill_placeholders(template: str, values: dict[str, str]) -> str:
    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        return values.get(key, match.group(0))

    return _PLACEHOLDER_RE.sub(_replace, template)


def _format_mood_label(mood_tag: str) -> str:
    return mood_tag.replace("_", " ").strip().lower()


async def _fetch_llm_templates_batch(
    *,
    user_id: str,
    time_slot: TimeSlot,
    specs: list[_CardSpec],
) -> dict[str, tuple[str, str, str]]:
    """Make at most ONE OpenAI call to phrase all cards using placeholder names ONLY."""
    api_key = settings.openai_api_key.get_secret_value().strip()
    if not api_key or not specs:
        return {}

    if daily_budget_store.get_usage(user_id) >= settings.max_user_daily_tokens:
        logger.info("Skipping header insight LLM call: daily budget reached user_id=%s", user_id)
        return {}

    card_requests = [
        {
            "id": spec.card_id,
            "kind": spec.kind,
            "fact_type": spec.fact_type,
            "allowed_placeholders": list(spec.values.keys()),
        }
        for spec in specs
        if spec.values
    ]
    if not card_requests:
        return {}

    prompt_payload = {
        "time_slot": time_slot,
        "cards": card_requests,
    }
    system_msg = (
        "Write warm, concise 2-line food-app header card templates as JSON: "
        '{"cards": [{"id": "...", "line1": "...", "line2": "...", "highlight": "..."}]}. '
        "For each card, use ONLY the placeholders listed in its allowed_placeholders. "
        "Never include any digits, numbers, dish names, or restaurant names. "
        "Each line must be under 45 characters."
    )

    try:
        async with httpx.AsyncClient(timeout=settings.header_insight_timeout_seconds) as client:
            response = await client.post(
                _OPENAI_CHAT_URL,
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": settings.header_insight_model,
                    "max_tokens": settings.header_insight_max_tokens,
                    "temperature": 0.4,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system_msg},
                        {"role": "user", "content": json.dumps(prompt_payload)},
                    ],
                },
            )
        if response.status_code != 200:
            logger.warning("Header insight LLM returned status=%d", response.status_code)
            return {}

        data = response.json()
        usage = data.get("usage")
        if isinstance(usage, dict):
            total_tokens = usage.get("total_tokens")
            if isinstance(total_tokens, int) and total_tokens > 0:
                daily_budget_store.add_tokens(user_id, total_tokens)

        content = data["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        raw_cards = parsed.get("cards") if isinstance(parsed, dict) else None
        if not isinstance(raw_cards, list):
            return {}

        allowed_by_id = {c["id"]: set(c["allowed_placeholders"]) for c in card_requests}
        validated: dict[str, tuple[str, str, str]] = {}
        for item in raw_cards:
            if not isinstance(item, dict):
                continue
            card_id = item.get("id")
            if not isinstance(card_id, str) or card_id not in allowed_by_id:
                continue
            tpl = validate_llm_template_payload(item, allowed_by_id[card_id])
            if tpl is not None:
                validated[card_id] = tpl
        return validated
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        logger.warning("Header insight LLM fallback triggered: %s", type(exc).__name__)
        return {}


class HeaderInsightCache:
    """Per-user Redis cache for insight responses and daily picked fact IDs."""

    def __init__(
        self,
        redis_client: Any | None = None,
        prefix: str = "s2e:header_insight:",
    ) -> None:
        self._redis_client = redis_client
        self._prefix = prefix
        self._daily_prefix = "s2e:header_insight_facts:"
        self._memory: dict[str, tuple[float, Any]] = {}
        self._dev_skip_until: float = 0.0

    def _key(self, user_id: str | int, date_key: str, slot: TimeSlot) -> str:
        return f"{self._prefix}{user_id}:{date_key}:{slot}"

    def _daily_key(self, user_id: str | int, date_key: str) -> str:
        return f"{self._daily_prefix}{user_id}:{date_key}"

    def _get_client(self) -> Any:
        if self._redis_client is None:
            self._redis_client = create_redis_client()
        return self._redis_client

    def _get_raw(self, key: str) -> Any | None:
        if _is_dev_env() and time.monotonic() < self._dev_skip_until:
            entry = self._memory.get(key)
            if entry is None:
                return None
            expires_at, payload = entry
            if time.monotonic() >= expires_at:
                del self._memory[key]
                return None
            return payload
        try:
            raw = self._get_client().get(key)
            if raw is None:
                return None
            return json.loads(raw)
        except (redis.exceptions.RedisError, ValueError) as exc:
            if _is_dev_env():
                _warn_redis_fallback("header_insight_cache", exc)
                self._dev_skip_until = time.monotonic() + 30.0
                entry = self._memory.get(key)
                if entry and time.monotonic() < entry[0]:
                    return entry[1]
            return None

    def _set_raw(self, key: str, payload: Any, ttl_seconds: int) -> None:
        if _is_dev_env() and time.monotonic() < self._dev_skip_until:
            self._memory[key] = (time.monotonic() + ttl_seconds, payload)
            return
        try:
            self._get_client().set(key, json.dumps(payload), ex=max(1, ttl_seconds))
        except redis.exceptions.RedisError as exc:
            if _is_dev_env():
                _warn_redis_fallback("header_insight_cache", exc)
                self._dev_skip_until = time.monotonic() + 30.0
                self._memory[key] = (time.monotonic() + ttl_seconds, payload)

    def get(self, user_id: str | int, date_key: str, slot: TimeSlot) -> dict[str, Any] | None:
        data = self._get_raw(self._key(user_id, date_key, slot))
        return data if isinstance(data, dict) else None

    def set(
        self,
        user_id: str | int,
        date_key: str,
        slot: TimeSlot,
        payload: dict[str, Any],
        ttl_seconds: int,
    ) -> None:
        self._set_raw(self._key(user_id, date_key, slot), payload, ttl_seconds)

    def get_daily_fact_ids(self, user_id: str | int, date_key: str) -> list[str] | None:
        data = self._get_raw(self._daily_key(user_id, date_key))
        if isinstance(data, list) and all(isinstance(x, str) for x in data):
            return data
        return None

    def set_daily_fact_ids(
        self,
        user_id: str | int,
        date_key: str,
        fact_ids: list[str],
        ttl_seconds: int = 172800,
    ) -> None:
        self._set_raw(self._daily_key(user_id, date_key), fact_ids, ttl_seconds)

    def invalidate_user(self, user_id: str | int) -> None:
        prefixes = (
            f"{self._prefix}{user_id}:",
            f"{self._daily_prefix}{user_id}:",
        )
        for key in [k for k in self._memory if k.startswith(prefixes)]:
            del self._memory[key]
        if _is_dev_env() and time.monotonic() < self._dev_skip_until:
            return
        try:
            client = self._get_client()
            for prefix in prefixes:
                keys = list(client.scan_iter(match=f"{prefix}*"))
                if keys:
                    client.delete(*keys)
        except redis.exceptions.RedisError:
            pass

    def reset(self) -> None:
        self._memory.clear()
        self._dev_skip_until = 0.0
        if self._redis_client is not None:
            try:
                for prefix in (self._prefix, self._daily_prefix):
                    keys = list(self._redis_client.scan_iter(match=f"{prefix}*"))
                    if keys:
                        self._redis_client.delete(*keys)
            except redis.exceptions.RedisError:
                pass


header_insight_cache = HeaderInsightCache()


def invalidate_header_insight_cache(user_id: str | int) -> None:
    """Clear cached header insights and daily fact selection for user_id."""
    header_insight_cache.invalidate_user(user_id)


def _serialize_result(result: HeaderInsightResult) -> dict[str, Any]:
    return {
        "time_slot": result.time_slot,
        "has_history": result.has_history,
        "source": result.source,
        "cards": [
            {
                "kind": c.kind,
                "badge": c.badge,
                "line1": c.line1,
                "line2": c.line2,
                "highlight": c.highlight,
            }
            for c in result.cards
        ],
    }


def _deserialize_result(data: dict[str, Any]) -> HeaderInsightResult:
    raw_cards = data.get("cards", [])
    cards = [
        InsightCardView(
            kind=c["kind"],
            badge=str(c["badge"]),
            line1=str(c["line1"]),
            line2=str(c["line2"]),
            highlight=str(c["highlight"]),
        )
        for c in raw_cards
    ]
    return HeaderInsightResult(
        time_slot=data["time_slot"],
        has_history=bool(data["has_history"]),
        source=data["source"],
        cards=cards,
    )


def _rank_suggested_dishes(
    *,
    slot: TimeSlot,
    pref: PreferenceRecord,
    menu_dishes: list[MenuDish],
    favorite_item_ids: set[str],
    ordered_item_ids: set[str],
    limit: int = 3,
) -> list[MenuDish]:
    safe_dishes = [d for d in menu_dishes if is_dish_safe_for_preferences(d, pref)]
    slot_courses = _SLOT_COURSES[slot]
    scored: list[tuple[int, int, str, MenuDish]] = []
    for dish in safe_dishes:
        score = 0
        if dish.course in slot_courses:
            score += 4
        if dish.item_id in favorite_item_ids:
            score += 3
        if dish.item_id in ordered_item_ids:
            score += 2
        scored.append((-score, 0 if dish.course in slot_courses else 1, dish.name.lower(), dish))
    scored.sort(key=lambda item: (item[0], item[1], item[2]))
    return [entry[3] for entry in scored[:limit]]


def _build_fact_pool(
    *,
    orders: list[OrderRecord],
    mood_stats: list[Any],
    menu_dishes: list[MenuDish],
    now_ist: datetime,
) -> list[_CardSpec]:
    """Build deterministic pool of supported facts from the user's own orders."""
    pool: list[_CardSpec] = []
    dish_by_id = {d.item_id: d for d in menu_dishes}
    dish_by_name = {d.name.strip().lower(): d for d in menu_dishes}

    month_orders = [
        o
        for o in orders
        if o.placed_at.astimezone(IST).year == now_ist.year
        and o.placed_at.astimezone(IST).month == now_ist.month
    ]
    prev_year, prev_month = _prev_month(now_ist.year, now_ist.month)
    last_month_orders = [
        o
        for o in orders
        if o.placed_at.astimezone(IST).year == prev_year
        and o.placed_at.astimezone(IST).month == prev_month
    ]

    # 1. Top dish this IST month (count >= 2)
    dish_counts: Counter[str] = Counter()
    dish_display: dict[str, str] = {}
    for order in month_orders:
        seen_in_order: set[str] = set()
        for item in order.items:
            key = item.name.strip().lower()
            if key and key not in seen_in_order:
                seen_in_order.add(key)
                dish_counts[key] += 1
                dish_display.setdefault(key, item.name.strip())
    if dish_counts:
        top_key, top_count = dish_counts.most_common(1)[0]
        if top_count >= 2:
            pool.append(
                _CardSpec(
                    card_id="monthly_dish_count",
                    kind="fact",
                    fact_type="monthly_dish_count",
                    values={"dish": dish_display[top_key], "count": str(top_count)},
                    line1_tpl="You've ordered {dish} {count} times",
                    line2_tpl="this month — clearly a favorite!",
                    highlight_tpl="{dish} {count} times",
                )
            )

    # 2. Top mood dish from user_mood_dish_stats
    if mood_stats:
        top_mood = mood_stats[0]
        mood_label = _format_mood_label(top_mood.mood_tag)
        pool.append(
            _CardSpec(
                card_id="mood_dish",
                kind="fact",
                fact_type="mood_dish",
                values={"dish": top_mood.name, "mood": mood_label},
                line1_tpl="For a {mood} mood, you go",
                line2_tpl="back to {dish}!",
                highlight_tpl="{dish}",
            )
        )

    # 3. Favorite restaurant overall
    rest_counts: Counter[str] = Counter()
    rest_display: dict[str, str] = {}
    for order in orders:
        key = order.restaurant_name.strip().lower()
        if key:
            rest_counts[key] += 1
            rest_display.setdefault(key, order.restaurant_name.strip())
    if rest_counts:
        top_key, top_count = rest_counts.most_common(1)[0]
        rest_name = rest_display[top_key]
        if top_count >= 2:
            pool.append(
                _CardSpec(
                    card_id="favorite_restaurant",
                    kind="fact",
                    fact_type="favorite_restaurant",
                    values={"restaurant": rest_name, "count": str(top_count)},
                    line1_tpl="You've ordered from {restaurant}",
                    line2_tpl="{count} times so far!",
                    highlight_tpl="{restaurant}",
                )
            )
        else:
            pool.append(
                _CardSpec(
                    card_id="favorite_restaurant",
                    kind="fact",
                    fact_type="favorite_restaurant",
                    values={"restaurant": rest_name, "count": "1"},
                    line1_tpl="Your latest pick was",
                    line2_tpl="{restaurant}!",
                    highlight_tpl="{restaurant}",
                )
            )

    # 4. Top cuisine (from menu metadata on ordered dishes, >= 2 orders)
    cuisine_counts: Counter[str] = Counter()
    spice_counts: Counter[str] = Counter()
    for order in orders:
        order_cuisines: set[str] = set()
        order_spices: set[str] = set()
        for item in order.items:
            matched = dish_by_id.get(item.item_id) or dish_by_name.get(item.name.strip().lower())
            if matched is None:
                continue
            for c in matched.cuisines:
                if c.strip():
                    order_cuisines.add(c.strip().title())
            if matched.spice:
                order_spices.add(matched.spice.strip().lower())
        for c in order_cuisines:
            cuisine_counts[c] += 1
        for s in order_spices:
            spice_counts[s] += 1

    if cuisine_counts:
        top_cuisine, cuisine_n = cuisine_counts.most_common(1)[0]
        if cuisine_n >= 2:
            pool.append(
                _CardSpec(
                    card_id="top_cuisine",
                    kind="fact",
                    fact_type="top_cuisine",
                    values={"cuisine": top_cuisine, "count": str(cuisine_n)},
                    line1_tpl="{cuisine} leads your orders",
                    line2_tpl="with {count} recent picks!",
                    highlight_tpl="{cuisine}",
                )
            )

    # 5. Taste pattern (dominant spice level across >= 2 orders)
    if spice_counts:
        top_spice, spice_n = spice_counts.most_common(1)[0]
        if spice_n >= 2:
            pool.append(
                _CardSpec(
                    card_id="taste_pattern",
                    kind="fact",
                    fact_type="taste_pattern",
                    values={"spice": top_spice},
                    line1_tpl="Your taste pattern leans",
                    line2_tpl="{spice} on the spice scale!",
                    highlight_tpl="{spice}",
                )
            )

    # 6. Month-over-month order count change (only when last month > 0 and different)
    if last_month_orders and len(month_orders) != len(last_month_orders):
        diff = abs(len(month_orders) - len(last_month_orders))
        direction = "up" if len(month_orders) > len(last_month_orders) else "down"
        unit = "order" if diff == 1 else "orders"
        pool.append(
            _CardSpec(
                card_id="month_over_month",
                kind="fact",
                fact_type="month_over_month",
                values={"direction": direction, "count": str(diff), "unit": unit},
                line1_tpl="You're {direction} {count} {unit}",
                line2_tpl="compared to last month!",
                highlight_tpl="{direction} {count} {unit}",
            )
        )

    return pool


def _select_daily_facts(
    *,
    user_id: int,
    date_key: str,
    now_ist: datetime,
    pool: list[_CardSpec],
    limit: int = 2,
) -> list[_CardSpec]:
    """Select up to 2 facts once per IST day, preferring facts not shown yesterday."""
    if not pool:
        return []
    by_id = {f.card_id: f for f in pool}

    cached_today = header_insight_cache.get_daily_fact_ids(user_id, date_key)
    if cached_today is not None:
        valid_today = [by_id[fid] for fid in cached_today if fid in by_id]
        if valid_today:
            return valid_today[:limit]

    yesterday_key = (now_ist - timedelta(days=1)).strftime("%Y-%m-%d")
    yesterday_ids = set(header_insight_cache.get_daily_fact_ids(user_id, yesterday_key) or [])

    unseen = [f for f in pool if f.card_id not in yesterday_ids]
    seen = [f for f in pool if f.card_id in yesterday_ids]
    selected = (unseen + seen)[:limit]
    header_insight_cache.set_daily_fact_ids(user_id, date_key, [f.card_id for f in selected])
    return selected


def _make_recommendation_spec(dish: MenuDish, slot: TimeSlot, idx: int) -> _CardSpec:
    slot_label = _SLOT_LABELS[slot]
    return _CardSpec(
        card_id=f"rec_{idx}",
        kind="recommendation",
        fact_type="slot_suggestion",
        values={"dish": dish.name, "slot": slot_label},
        line1_tpl="How about {dish}",
        line2_tpl="for your {slot} craving?",
        highlight_tpl="{dish}",
    )


def _spec_to_view(spec: _CardSpec, llm_tpl: tuple[str, str, str] | None) -> InsightCardView:
    if llm_tpl is not None:
        l1, l2, hl = llm_tpl
    else:
        l1, l2, hl = spec.line1_tpl, spec.line2_tpl, spec.highlight_tpl
    return InsightCardView(
        kind=spec.kind,
        badge="Fun Fact" if spec.kind == "fact" else "Craving now",
        line1=_fill_placeholders(l1, spec.values),
        line2=_fill_placeholders(l2, spec.values),
        highlight=_fill_placeholders(hl, spec.values),
    )


async def get_header_insight(
    user_id: int,
    *,
    now: datetime | None = None,
) -> HeaderInsightResult:
    """Compute or return cached rotating 3-card header insight for the authenticated user."""
    now_utc = now or datetime.now(UTC)
    now_ist = now_utc.astimezone(IST)
    date_key = _ist_date_key(now_utc)
    slot = get_ist_time_slot(now_utc)

    cached = header_insight_cache.get(user_id, date_key, slot)
    if cached is not None:
        return _deserialize_result(cached)

    order_repo = get_order_repository()
    raw_orders, _ = await order_repo.list_by_user(user_id, limit=200, offset=0)
    orders = [o for o in raw_orders if o.status.upper() != "FAILED"]

    pref = await get_preference_repository().get_by_user(user_id)
    if pref is None:
        pref = PreferenceRecord(user_id=user_id)

    fav_repo = get_favorite_repository()
    fav_dishes = await fav_repo.list_dishes(user_id)
    mood_stats = await fav_repo.list_mood_dish_stats(user_id)
    menu_dishes = get_menu_provider().get_dishes()

    favorite_item_ids = {d.item_id for d in fav_dishes}
    ordered_item_ids = {item.item_id for o in orders for item in o.items}
    suggested_dishes = _rank_suggested_dishes(
        slot=slot,
        pref=pref,
        menu_dishes=menu_dishes,
        favorite_item_ids=favorite_item_ids,
        ordered_item_ids=ordered_item_ids,
        limit=3,
    )

    if not orders:
        welcome_card = InsightCardView(
            kind="fact",
            badge="Fun Fact",
            line1="Welcome! Place your first order",
            line2="to unlock tasty insights here.",
            highlight="first order",
        )
        rec_cards = [
            _spec_to_view(_make_recommendation_spec(dish, slot, i), None)
            for i, dish in enumerate(suggested_dishes[:2])
        ]
        result = HeaderInsightResult(
            time_slot=slot,
            has_history=False,
            source="welcome",
            cards=[welcome_card, *rec_cards],
        )
        header_insight_cache.set(
            user_id,
            date_key,
            slot,
            _serialize_result(result),
            settings.header_insight_cache_ttl_seconds,
        )
        return result

    fact_pool = _build_fact_pool(
        orders=orders,
        mood_stats=mood_stats,
        menu_dishes=menu_dishes,
        now_ist=now_ist,
    )
    selected_facts = _select_daily_facts(
        user_id=user_id,
        date_key=date_key,
        now_ist=now_ist,
        pool=fact_pool,
        limit=2,
    )

    rec_needed = max(1, 3 - len(selected_facts))
    selected_recs = [
        _make_recommendation_spec(dish, slot, i)
        for i, dish in enumerate(suggested_dishes[:rec_needed])
    ]
    if not selected_recs and not selected_facts:
        selected_recs = [
            _CardSpec(
                card_id="rec_empty",
                kind="recommendation",
                fact_type="generic_prompt",
                values={"slot": _SLOT_LABELS[slot]},
                line1_tpl="Tell me what sounds good",
                line2_tpl="for {slot} — I'll build your cart.",
                highlight_tpl="{slot}",
            )
        ]

    specs: list[_CardSpec] = [*selected_facts, *selected_recs][:3]

    llm_attempted = bool(settings.openai_api_key.get_secret_value().strip())
    llm_templates: dict[str, tuple[str, str, str]] = {}
    if llm_attempted:
        llm_templates = await _fetch_llm_templates_batch(
            user_id=str(user_id),
            time_slot=slot,
            specs=specs,
        )

    cards = [_spec_to_view(spec, llm_templates.get(spec.card_id)) for spec in specs]
    all_llm = llm_attempted and len(llm_templates) == sum(1 for s in specs if s.values)
    source: Literal["llm", "template"] = "llm" if all_llm else "template"

    result = HeaderInsightResult(
        time_slot=slot,
        has_history=True,
        source=source,
        cards=cards,
    )
    ttl = (
        settings.header_insight_cache_ttl_seconds
        if (source == "llm" or not llm_attempted)
        else settings.header_insight_fallback_ttl_seconds
    )
    header_insight_cache.set(user_id, date_key, slot, _serialize_result(result), ttl)
    return result
