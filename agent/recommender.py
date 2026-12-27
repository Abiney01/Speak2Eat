"""Two-stage dish recommender: hard safety/budget filters + personalized ranking."""

from __future__ import annotations

import hashlib
import logging
import math
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from untrusted import _strip_control_and_invisible

logger = logging.getLogger("speak2eat.recommender")

MAX_RECOMMENDATIONS = 2

ALLOWED_MOOD_TAGS = frozenset(
    {
        "comfort",
        "light",
        "spicy_craving",
        "celebrate",
        "quick",
        "healthy",
    }
)

_ALLERGEN_KEYWORDS: dict[str, frozenset[str]] = {
    "peanuts": frozenset({"peanut", "peanuts", "groundnut", "groundnuts", "moongphali"}),
    "tree_nuts": frozenset(
        {
            "almond",
            "almonds",
            "cashew",
            "cashews",
            "kaju",
            "pistachio",
            "pistachios",
            "walnut",
            "walnuts",
            "hazelnut",
            "pecan",
            "badam",
            "nut",
            "nuts",
        }
    ),
    "dairy": frozenset(
        {
            "dairy",
            "milk",
            "paneer",
            "butter",
            "ghee",
            "cheese",
            "cream",
            "curd",
            "yogurt",
            "lassi",
            "malai",
            "khoya",
            "kulfi",
        }
    ),
    "eggs": frozenset({"egg", "eggs", "omelette", "omelet", "mayo", "mayonnaise"}),
    "gluten": frozenset(
        {
            "gluten",
            "wheat",
            "maida",
            "naan",
            "roti",
            "paratha",
            "parotta",
            "kulcha",
            "bread",
            "pasta",
            "noodle",
            "noodles",
            "samosa",
        }
    ),
    "soy": frozenset({"soy", "soya", "tofu", "edamame", "soybean"}),
    "fish": frozenset(
        {
            "fish",
            "meen",
            "nethili",
            "vanjaram",
            "pomfret",
            "tuna",
            "salmon",
            "mackerel",
            "sardine",
            "sardines",
            "anchovy",
            "anchovies",
            "kingfish",
            "seer",
            "rohu",
            "katla",
            "surmai",
            "bangda",
            "hilsa",
        }
    ),
    "shellfish": frozenset(
        {"shellfish", "prawn", "prawns", "shrimp", "crab", "lobster", "clam", "mussel"}
    ),
    "sesame": frozenset({"sesame", "til", "tahini"}),
    "mustard": frozenset({"mustard", "sarson", "rai"}),
    "sulfites": frozenset({"sulfite", "sulfites", "sulphite", "sulphites"}),
}

_NON_VEG_KEYWORDS = frozenset(
    {
        "chicken",
        "mutton",
        "lamb",
        "fish",
        "prawn",
        "prawns",
        "shrimp",
        "crab",
        "beef",
        "pork",
        "meat",
        "keema",
    }
)
_JAIN_EXCLUDED_KEYWORDS = frozenset({"onion", "garlic", "potato", "aloo", "egg", "eggs"})
_VEGAN_EXCLUDED_KEYWORDS = _ALLERGEN_KEYWORDS["dairy"] | _ALLERGEN_KEYWORDS["eggs"]

_ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanuts",
    "tree_nut": "tree_nuts",
    "egg": "eggs",
}

# Single canonical spice order: none < mild < medium < hot = spicy < extra_hot = extra_spicy
_SPICE_ORDER: dict[str, int] = {
    "none": 0,
    "mild": 1,
    "medium": 2,
    "hot": 3,
    "spicy": 3,
    "extra_hot": 4,
    "extra_spicy": 4,
}


def _normalize_allergen_token(raw: str) -> str:
    cleaned = raw.strip().lower().replace("-", "_").replace(" ", "_")
    return _ALLERGEN_ALIASES.get(cleaned, cleaned)


def _spice_rank(value: str | None) -> int | None:
    if not isinstance(value, str):
        return None
    norm = value.strip().lower().replace("-", "_").replace(" ", "_")
    return _SPICE_ORDER.get(norm)

_MOOD_HEURISTIC_KEYWORDS: dict[str, frozenset[str]] = {
    "comfort": frozenset({"dosa", "dal", "khichdi", "biryani", "butter", "pongal", "curd"}),
    "light": frozenset({"idli", "poha", "upma", "dosa", "salad", "soup", "steamed"}),
    "spicy_craving": frozenset({"tikka", "masala", "spicy", "chili", "chilli", "chettinad", "pepper"}),
    "celebrate": frozenset({"biryani", "tikka", "lassi", "feast", "special", "platter"}),
    "quick": frozenset({"idli", "vada", "dosa", "poha", "upma", "coffee", "roll"}),
    "healthy": frozenset({"idli", "poha", "upma", "salad", "grilled", "steamed", "oats"}),
}


@dataclass(frozen=True)
class FavoriteRestaurantRef:
    """Compact favorite restaurant reference."""

    provider: str
    restaurant_id: str
    name: str


@dataclass(frozen=True)
class FavoriteDishRef:
    """Compact favorite dish reference."""

    provider: str
    restaurant_id: str
    item_id: str
    name: str
    restaurant_name: str | None = None
    price_paise: int = 0
    order_count: int = 0
    last_ordered_at: str | None = None


@dataclass(frozen=True)
class MoodDishRef:
    """Compact mood-to-dish historical link."""

    provider: str
    restaurant_id: str
    item_id: str
    name: str
    mood_tag: str
    order_count: int = 1


@dataclass(frozen=True)
class TasteProfile:
    """Session-cached user taste profile for prompt context and recommendation."""

    user_id: int | None = None
    cuisines: tuple[str, ...] = ()
    spice_level: str | None = None
    diet: str | None = None
    allergies: tuple[str, ...] = ()
    budget_min_paise: int | None = None
    budget_max_paise: int | None = None
    dislikes: tuple[str, ...] = ()
    favorite_restaurants: tuple[FavoriteRestaurantRef, ...] = ()
    favorite_dishes: tuple[FavoriteDishRef, ...] = ()
    mood_dishes: tuple[MoodDishRef, ...] = ()


@dataclass(frozen=True)
class Recommendation:
    """Ranked dish suggestion with a short machine-readable reason code."""

    item_id: str
    restaurant_id: str
    name: str
    price_paise: int
    veg: bool
    reason_code: str
    score: float
    tags: tuple[str, ...] = field(default_factory=tuple)
    is_familiar: bool = False
    allergen_status: str = "unknown"  # "verified_safe" | "unknown"
    over_budget: bool = False


def dish_text_hash(name: str, description: str = "") -> str:
    """Return a stable SHA-256 hex digest keying embeddings by normalized dish text."""
    norm_name = _strip_control_and_invisible(name).lower()
    norm_desc = _strip_control_and_invisible(description).lower()
    combined = f"{norm_name} {norm_desc}".strip()
    return hashlib.sha256(combined.encode("utf-8")).hexdigest()


def _normalized_item_text(item: dict[str, Any]) -> str:
    name = str(item.get("name") or "")
    desc = str(item.get("description") or "")
    raw_tags = item.get("tags") or []
    tags_str = " ".join(str(t) for t in raw_tags) if isinstance(raw_tags, (list, tuple)) else ""
    return _strip_control_and_invisible(f"{name} {desc} {tags_str}").lower()


def _contains_any_word(text: str, words: frozenset[str] | set[str]) -> bool:
    tokens = set(re.findall(r"[a-z0-9]+", text.lower()))
    return bool(tokens & words)


def _contains_phrase(text: str, phrase: str) -> bool:
    cleaned = _strip_control_and_invisible(phrase).lower()
    if not cleaned:
        return False
    pattern = re.compile(rf"(?<![a-z0-9]){re.escape(cleaned)}(?![a-z0-9])", re.IGNORECASE)
    return bool(pattern.search(text))


def _check_availability_conflict(
    item: dict[str, Any],
    *,
    open_restaurant_ids: set[str] | frozenset[str] | None = None,
) -> str | None:
    """Return a short reason if the item or its restaurant is unavailable; else None."""
    if (
        item.get("available") is False
        or item.get("is_available") is False
        or item.get("in_stock") is False
    ):
        return "is currently unavailable"
    if item.get("restaurant_open") is False:
        return "is from a restaurant that is currently closed"
    rest_id = str(item.get("restaurant_id") or "")
    if open_restaurant_ids is not None and rest_id not in open_restaurant_ids:
        return "is from a restaurant that is currently closed"
    return None


def check_safety_conflict(
    item: dict[str, Any],
    profile: TasteProfile,
    *,
    check_availability: bool = False,
    open_restaurant_ids: set[str] | frozenset[str] | None = None,
) -> str | None:
    """Return a short conflict reason if item violates availability, diet, allergies, or dislikes.

    Fails closed when data required for a diet or allergy check is missing/unknown:
    - `allergens=None` (or missing) is unsafe whenever the user has any allergy.
    - `vegan=None` (or missing) is unsafe for a vegan profile unless `diet == "vegan"`.
    - `jain=None` (or `False`) is unsafe for a Jain profile (filtered on the jain tag).
    """
    if not isinstance(item, dict):
        return "invalid item"

    if check_availability:
        avail_conflict = _check_availability_conflict(
            item, open_restaurant_ids=open_restaurant_ids
        )
        if avail_conflict is not None:
            return avail_conflict

    text = _normalized_item_text(item)
    raw_tags = item.get("tags") or []
    tag_set = (
        {str(t).strip().lower() for t in raw_tags}
        if isinstance(raw_tags, (list, tuple))
        else set()
    )
    item_diet = str(item.get("diet") or "").strip().lower()
    is_veg = item.get("veg")
    raw_vegan = item.get("vegan")
    raw_jain = item.get("jain")

    # 1. Diet (hard fail-closed)
    diet = (profile.diet or "").strip().lower()
    if diet in {"veg", "vegan", "jain"}:
        if is_veg is False or item_diet in {"non_veg", "eggetarian", "egg"}:
            return f"conflicts with your {diet} diet"
        if _contains_any_word(text, _NON_VEG_KEYWORDS):
            return f"conflicts with your {diet} diet"
        if (is_veg is None and not item_diet) or item.get("inferred") is True:
            return f"has an unverified diet tag for your {diet} preference; ask the user before adding"
        if diet == "vegan":
            if raw_vegan is False:
                return "conflicts with your vegan diet"
            is_marked_vegan = raw_vegan is True or item_diet == "vegan" or "vegan" in tag_set
            if not is_marked_vegan:
                if _contains_any_word(text, _VEGAN_EXCLUDED_KEYWORDS):
                    return "conflicts with your vegan diet"
                return "has an unverified vegan tag for your vegan diet; ask the user before adding"
        if diet == "jain":
            if raw_jain is False:
                return "is not marked Jain and conflicts with your jain diet"
            is_marked_jain = raw_jain is True or item_diet == "jain" or "jain" in tag_set
            if not is_marked_jain:
                return "has an unverified Jain tag for your jain diet; ask the user before adding"
    elif diet == "eggetarian":
        if _contains_any_word(text, _NON_VEG_KEYWORDS):
            return "conflicts with your eggetarian diet"
        if (
            is_veg is False
            and item_diet not in {"eggetarian", "egg"}
            and not _contains_any_word(text, _ALLERGEN_KEYWORDS["eggs"])
        ):
            return "conflicts with your eggetarian diet"
        if (is_veg is None and not item_diet) or item.get("inferred") is True:
            return "has an unverified diet tag for your eggetarian preference; ask the user before adding"

    # 2. Allergies (hard fail-closed: None/missing allergen data is unsafe)
    active_allergies = [
        _normalize_allergen_token(a)
        for a in profile.allergies
        if isinstance(a, str) and a.strip()
    ]
    if active_allergies:
        raw_allergens = item.get("allergens")
        if (
            not isinstance(raw_allergens, (list, tuple))
            or item.get("allergens_inferred") is True
        ):
            return "has unknown allergen information, which is unsafe for your allergy"
        item_allergens = {
            _normalize_allergen_token(str(a))
            for a in raw_allergens
            if isinstance(a, str) and a.strip()
        }
        for norm_allergy in active_allergies:
            if norm_allergy in item_allergens:
                return f"contains {norm_allergy}, which conflicts with your allergy"
            keywords = _ALLERGEN_KEYWORDS.get(norm_allergy)
            if keywords and _contains_any_word(text, keywords):
                return f"may contain {norm_allergy}, which conflicts with your allergy"

    # 3. Dislikes
    for dislike in profile.dislikes:
        if _contains_phrase(text, dislike):
            return f"contains {dislike}, which is on your dislikes list"

    return None


def passes_hard_filters(
    item: dict[str, Any],
    profile: TasteProfile,
    *,
    open_restaurant_ids: set[str] | frozenset[str] | None = None,
) -> bool:
    """Stage 1: return True iff item satisfies availability, diet, allergies, and dislikes.

    Per-order budget (budget_min_paise / budget_max_paise) is NOT a hard per-dish filter;
    dishes above budget_max_paise are marked over_budget and ranked after within-budget dishes.
    """
    if not isinstance(item, dict):
        return False

    # 1. Availability
    if _check_availability_conflict(item, open_restaurant_ids=open_restaurant_ids) is not None:
        return False

    # 2. Price must be a valid non-negative integer
    price_paise = item.get("price_paise")
    if isinstance(price_paise, bool) or not isinstance(price_paise, int) or price_paise < 0:
        return False

    # 3-5. Diet, allergies, dislikes
    return check_safety_conflict(item, profile) is None


def filter_menu_items(
    items: list[dict[str, Any]],
    profile: TasteProfile,
    *,
    open_restaurant_ids: set[str] | frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    """Return only menu items that pass all Stage 1 hard filters."""
    return [
        item
        for item in items
        if passes_hard_filters(item, profile, open_restaurant_ids=open_restaurant_ids)
    ]


def _recency_weight(last_ordered_at: str | None, *, half_life_days: float = 30.0) -> float:
    """Return exponential decay weight in (0.1, 1.0] based on age in days."""
    if not last_ordered_at:
        return 0.5
    try:
        dt = datetime.fromisoformat(str(last_ordered_at))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        age_days = max(0.0, (datetime.now(UTC) - dt.astimezone(UTC)).total_seconds() / 86400.0)
        return max(0.1, math.exp(-math.log(2) * age_days / half_life_days))
    except (ValueError, TypeError, OverflowError):
        return 0.5


def _allergen_status(item: dict[str, Any], profile: TasteProfile) -> str:
    """Return 'unknown' whenever the user has allergies and the item lacks explicit allergen tags."""
    if not profile.allergies:
        return "verified_safe" if isinstance(item.get("allergens"), list) else "unknown"
    raw = item.get("allergens")
    if not isinstance(raw, list):
        return "unknown"
    if item.get("allergens_inferred") is True:
        return "unknown"
    return "verified_safe"


def rank_menu_items(
    eligible_items: list[dict[str, Any]],
    profile: TasteProfile,
    *,
    mood: str | None = None,
    similarity_scores: dict[str, float] | None = None,
    pairing_counts: dict[str, int] | None = None,
    history_item_ids: set[str] | frozenset[str] | None = None,
    limit: int = MAX_RECOMMENDATIONS,
) -> list[Recommendation]:
    """Stage 2: rank already-filtered items and return at most `limit` (<= 2) suggestions.

    Scores combine:
    - recency-decayed history frequency (favorite dishes + order history)
    - preference match (cuisine, spice, budget, mood)
    - per-user pairing bonus (co-occurrence counts)
    - optional embedding similarity (when supplied)

    When `limit >= 2` and both familiar (history) and new (no history) candidates exist,
    returns one familiar pick and one new pick.
    """
    if not eligible_items or limit <= 0:
        return []
    capped_limit = min(limit, MAX_RECOMMENDATIONS)
    norm_mood = mood.strip().lower() if isinstance(mood, str) else None
    if norm_mood not in ALLOWED_MOOD_TAGS:
        norm_mood = None

    fav_rest_ids = {r.restaurant_id for r in profile.favorite_restaurants}
    fav_dish_by_id: dict[str, FavoriteDishRef] = {d.item_id: d for d in profile.favorite_dishes}
    pref_cuisines = {c.strip().lower() for c in profile.cuisines if c.strip()}
    pref_spice = (profile.spice_level or "").strip().lower()
    mood_dish_by_id: dict[str, MoodDishRef] = {}
    if norm_mood:
        for md in profile.mood_dishes:
            if md.mood_tag.strip().lower() == norm_mood:
                mood_dish_by_id[md.item_id] = md

    sim_map = similarity_scores or {}
    pair_map = pairing_counts or {}
    hist_ids = set(history_item_ids or ())
    scored: list[tuple[float, int, Recommendation]] = []

    for idx, item in enumerate(eligible_items):
        item_id = str(item.get("id") or "")
        rest_id = str(item.get("restaurant_id") or "")
        name = str(item.get("name") or "")
        desc = str(item.get("description") or "")
        price_paise = int(item.get("price_paise", 0))
        veg = bool(item.get("veg", True))
        if not item_id or not name:
            continue

        signals: list[tuple[float, str]] = []
        total_score = 0.0

        # Favorite dish + recency-decayed order count
        fav_dish = fav_dish_by_id.get(item_id)
        is_familiar = fav_dish is not None or item_id in hist_ids
        if fav_dish is not None:
            count = max(0, fav_dish.order_count)
            decay = _recency_weight(fav_dish.last_ordered_at)
            boost = (3.0 + min(count, 10) * 0.5) * (0.6 + 0.4 * decay)
            total_score += boost
            if count >= 2:
                signals.append((boost, f"ordered_{count}_times"))
            elif count == 1:
                signals.append((boost, "ordered_before"))
            else:
                signals.append((boost, "favorite_dish"))
        elif item_id in hist_ids:
            boost = 2.5
            total_score += boost
            signals.append((boost, "ordered_before"))

        # Preference match: cuisine
        item_cuisine = str(item.get("cuisine") or "").strip().lower()
        if pref_cuisines and item_cuisine and item_cuisine in pref_cuisines:
            c_boost = 1.6
            total_score += c_boost
            signals.append((c_boost, "matches_cuisine"))

        # Preference match: spice (ranking only, using canonical spice order)
        item_spice = str(item.get("spice") or "").strip().lower()
        pref_rank = _spice_rank(pref_spice)
        item_rank = _spice_rank(item_spice)
        if pref_rank is not None and item_rank is not None:
            if pref_rank == item_rank:
                sp_boost = 1.2
                total_score += sp_boost
                signals.append((sp_boost, "matches_spice"))
            elif abs(pref_rank - item_rank) == 1:
                sp_boost = 0.4
                total_score += sp_boost
                signals.append((sp_boost, "near_spice"))

        # Preference match: budget midpoint bonus (rewards items comfortably within budget)
        if profile.budget_max_paise is not None and profile.budget_max_paise > 0:
            ratio = price_paise / profile.budget_max_paise
            if 0.0 < ratio <= 1.0:
                b_boost = 0.6 if ratio <= 0.85 else 0.3
                total_score += b_boost
                signals.append((b_boost, "within_budget"))

        # Mood tag affinity from past orders (or mild heuristic)
        if norm_mood is not None:
            mood_ref = mood_dish_by_id.get(item_id)
            if mood_ref is not None:
                m_boost = 2.5 + min(max(1, mood_ref.order_count), 5) * 0.4
                total_score += m_boost
                signals.append((m_boost, f"matches_{norm_mood}"))
            else:
                heuristic_words = _MOOD_HEURISTIC_KEYWORDS.get(norm_mood, frozenset())
                if heuristic_words and _contains_any_word(_normalized_item_text(item), heuristic_words):
                    m_boost = 0.8
                    total_score += m_boost
                    signals.append((m_boost, f"matches_{norm_mood}"))

        # Favorite restaurant boost
        if rest_id in fav_rest_ids:
            r_boost = 1.5
            total_score += r_boost
            signals.append((r_boost, "favorite_restaurant"))

        # Pairing bonus (per-user co-occurrence from OrderItem)
        co_count = pair_map.get(item_id, 0)
        if isinstance(co_count, int) and co_count >= 2:
            p_boost = min(co_count, 5) * 0.6
            total_score += p_boost
            signals.append((p_boost, "pairs_with_order"))

        # Embedding similarity (keyed by dish text hash or item_id)
        text_hash = dish_text_hash(name, desc)
        sim = sim_map.get(text_hash, sim_map.get(item_id, 0.0))
        if isinstance(sim, (int, float)) and sim > 0.0:
            s_boost = min(max(float(sim), 0.0), 1.0) * 2.0
            total_score += s_boost
            signals.append((s_boost, "matches_taste"))

        # Small featured bonus for cold-start discovery
        if not is_familiar and item.get("is_featured") is True:
            total_score += 0.4
            if not signals:
                signals.append((0.4, "featured_pick"))

        if signals:
            signals.sort(key=lambda pair: pair[0], reverse=True)
            reason_code = signals[0][1]
        else:
            reason_code = "popular_pick"

        raw_tags = item.get("tags") or ()
        tags_tuple = (
            tuple(str(t) for t in raw_tags) if isinstance(raw_tags, (list, tuple)) else ()
        )
        is_over_budget = (
            profile.budget_max_paise is not None and price_paise > profile.budget_max_paise
        )
        scored.append(
            (
                total_score,
                -idx,  # deterministic tie-break preserving provider order
                Recommendation(
                    item_id=item_id,
                    restaurant_id=rest_id,
                    name=name,
                    price_paise=price_paise,
                    veg=veg,
                    reason_code=reason_code,
                    score=round(total_score, 4),
                    tags=tags_tuple,
                    is_familiar=is_familiar,
                    allergen_status=_allergen_status(item, profile),
                    over_budget=is_over_budget,
                ),
            )
        )

    scored.sort(key=lambda entry: (not entry[2].over_budget, entry[0], entry[1]), reverse=True)

    if capped_limit == 2:
        familiar = [entry for entry in scored if entry[2].is_familiar]
        novel = [entry for entry in scored if not entry[2].is_familiar]
        if familiar and novel:
            pair = sorted(
                [familiar[0], novel[0]],
                key=lambda entry: (not entry[2].over_budget, entry[0], entry[1]),
                reverse=True,
            )
            return [entry[2] for entry in pair]

    return [entry[2] for entry in scored[:capped_limit]]


def recommend_dishes(
    menu_items: list[dict[str, Any]],
    profile: TasteProfile,
    *,
    mood: str | None = None,
    open_restaurant_ids: set[str] | frozenset[str] | None = None,
    similarity_scores: dict[str, float] | None = None,
    pairing_counts: dict[str, int] | None = None,
    history_item_ids: set[str] | frozenset[str] | None = None,
    limit: int = MAX_RECOMMENDATIONS,
) -> list[Recommendation]:
    """Run Stage 1 hard filters followed by Stage 2 ranking."""
    eligible = filter_menu_items(
        menu_items,
        profile,
        open_restaurant_ids=open_restaurant_ids,
    )
    return rank_menu_items(
        eligible,
        profile,
        mood=mood,
        similarity_scores=similarity_scores,
        pairing_counts=pairing_counts,
        history_item_ids=history_item_ids,
        limit=limit,
    )


@dataclass(frozen=True)
class DishSuggestion:
    """Single dish suggestion inside a restaurant recommendation."""

    item_id: str
    restaurant_id: str
    name: str
    price_paise: int
    veg: bool
    diet: str
    spice: str
    allergen_status: str
    is_familiar: bool
    over_budget: bool = False


@dataclass(frozen=True)
class RestaurantRecommendation:
    """Grouped recommendation for one restaurant with 1..N dishes."""

    restaurant_id: str
    name: str
    cuisines: tuple[str, ...]
    dishes: tuple[DishSuggestion, ...]


@dataclass(frozen=True)
class RestaurantRecommendationResult:
    """Structured result for restaurant-level discovery/recommendation requests."""

    groups: tuple[RestaurantRecommendation, ...]
    requested_count: int
    matched_count: int
    reasons: tuple[str, ...] = ()
    all_matching_already_offered: bool = False


_DIET_STRICTNESS: dict[str, int] = {
    "non_veg": 0,
    "eggetarian": 1,
    "veg": 2,
    "vegan": 3,
    "jain": 3,
}


def _normalize_cuisine_tokens(raw: str | list[str] | tuple[str, ...] | None) -> set[str]:
    if not raw:
        return set()
    if isinstance(raw, (list, tuple)):
        text = " ".join(str(x) for x in raw)
    else:
        text = str(raw)
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _primary_cuisine_key(restaurant: dict[str, Any]) -> str:
    raw = restaurant.get("cuisines") if restaurant.get("cuisines") is not None else restaurant.get("cuisine")
    if isinstance(raw, (list, tuple)) and raw:
        first = str(raw[0]).strip().lower()
    elif isinstance(raw, str) and raw.strip():
        first = raw.split(",")[0].strip().lower()
    else:
        first = "other"
    return " ".join(first.replace("_", " ").split())


def _cuisine_tuple(restaurant: dict[str, Any]) -> tuple[str, ...]:
    raw = restaurant.get("cuisines") if restaurant.get("cuisines") is not None else restaurant.get("cuisine")
    if isinstance(raw, (list, tuple)):
        return tuple(str(c).strip() for c in raw if str(c).strip())
    if isinstance(raw, str) and raw.strip():
        return tuple(part.strip() for part in raw.split(",") if part.strip())
    return ()


def _spice_match_tier(item_spice: str | None, requested_spice: str | None) -> int:
    """Return tier (2=exact/high match, 1=adjacent/medium, 0=other) for spice ranking."""
    req = (requested_spice or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not req:
        return 0
    item_rank = _spice_rank(item_spice)
    if item_rank is None:
        return 0
    if req == "high":
        if item_rank >= 3:  # hot or extra_hot
            return 2
        if item_rank == 2:  # medium
            return 1
        return 0
    req_rank = _spice_rank(req)
    if req_rank is None:
        return 0
    if item_rank == req_rank:
        return 2
    if abs(item_rank - req_rank) == 1:
        return 1
    return 0


def _matches_requested_diet(item: dict[str, Any], requested_diet: str | None) -> bool:
    """Apply an additional per-turn diet filter (on top of saved profile safety checks)."""
    req = (requested_diet or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not req:
        return True
    item_diet = str(item.get("diet") or "").strip().lower()
    is_veg = item.get("veg")
    if req == "non_veg":
        return is_veg is False or item_diet == "non_veg"
    if req in {"veg", "vegan", "jain", "eggetarian"}:
        # Already enforced strictly if passed via effective_profile
        return True
    return True


def _resolve_effective_profile(
    profile: TasteProfile,
    requested_diet: str | None,
) -> tuple[TasteProfile, str | None, str | None]:
    """Return (effective_profile, post_filter_diet, conflict_reason).

    Saved allergies, dislikes, budget, and stricter saved diets are NEVER relaxed.
    """
    req = (requested_diet or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not req:
        return profile, None, None

    saved = (profile.diet or "").strip().lower()
    if saved and saved in _DIET_STRICTNESS and req in _DIET_STRICTNESS:
        if _DIET_STRICTNESS[req] < _DIET_STRICTNESS[saved]:
            return (
                profile,
                None,
                f"your saved {saved} diet blocks {req.replace('_', '-')} dishes",
            )
        if _DIET_STRICTNESS[req] == _DIET_STRICTNESS[saved] and req != saved:
            # e.g., saved vegan, requested jain (or vice versa): enforce both is unsafe to silently merge
            # Keep saved diet strictly; note it in reasons.
            return profile, None, f"your saved {saved} diet was kept over {req}"
    if req in {"veg", "vegan", "jain", "eggetarian"}:
        from dataclasses import replace

        return replace(profile, diet=req), None, None
    return profile, req, None


def recommend_restaurants(
    restaurants: list[dict[str, Any]],
    menus_by_restaurant: dict[str, list[dict[str, Any]]],
    profile: TasteProfile,
    *,
    ordered_restaurant_ids: set[str] | frozenset[str] = frozenset(),
    ordered_item_ids: set[str] | frozenset[str] = frozenset(),
    excluded_restaurant_ids: set[str] | frozenset[str] = frozenset(),
    new_only: str | None = None,
    restaurant_count: int = 3,
    dishes_per_restaurant: int = 2,
    cuisine: str | None = None,
    distinct_cuisines: bool = False,
    spice: str | None = None,
    diet: str | None = None,
    mood: str | None = None,
    max_price_paise: int | None = None,
    open_restaurant_ids: set[str] | frozenset[str] | None = None,
) -> RestaurantRecommendationResult:
    """Select up to `restaurant_count` restaurants with `dishes_per_restaurant` dishes each.

    - Enforces availability, saved diet, allergies, and dislikes unconditionally.
    - Per-order budget (`budget_min_paise` / `budget_max_paise`) is NOT a hard filter:
      dishes within `budget_max_paise` are ranked first and those above are marked `over_budget=True`.
    - Explicit per-request `max_price_paise` filters only that search.
    - When `new_only == "restaurants"`, excludes every restaurant with a successful order.
    - When `new_only == "dishes"`, excludes every previously ordered dish.
    - Never backfills shortfalls with previously ordered restaurants or dishes.
    - When `spice == "high"`, ranks `hot`/`extra_hot` dishes strictly first.
    """
    req_count = max(1, min(int(restaurant_count), 10))
    req_dishes = max(1, min(int(dishes_per_restaurant), 5))
    norm_new = (new_only or "").strip().lower() or None
    norm_cuisine_tokens = _normalize_cuisine_tokens(cuisine)
    norm_spice = (spice or "").strip().lower() or (profile.spice_level or "").strip().lower() or None
    norm_mood = (mood or "").strip().lower() or None
    if norm_mood not in ALLOWED_MOOD_TAGS:
        norm_mood = None

    effective_profile, post_filter_diet, diet_conflict = _resolve_effective_profile(profile, diet)
    reasons: list[str] = []
    if diet_conflict:
        reasons.append(diet_conflict)

    skipped_ordered_rests = 0
    skipped_already_offered = 0
    skipped_cuisine = 0
    skipped_unknown_allergen = False
    skipped_unavailable = 0
    skipped_safety = 0
    skipped_ordered_dishes = 0
    skipped_max_price = 0
    matching_if_not_excluded = 0

    candidates: list[tuple[tuple[int, int, int, float, int], dict[str, Any], list[tuple[tuple[int, int, int, float, int], dict[str, Any]]]]] = []

    for r_idx, rest in enumerate(restaurants):
        rid = str(rest.get("id") or "").strip()
        if not rid:
            continue
        if open_restaurant_ids is not None and rid not in open_restaurant_ids:
            skipped_unavailable += 1
            continue
        if norm_cuisine_tokens:
            rest_tokens = _normalize_cuisine_tokens(
                rest.get("cuisines") if rest.get("cuisines") is not None else rest.get("cuisine")
            )
            if not norm_cuisine_tokens.issubset(rest_tokens):
                skipped_cuisine += 1
                continue
        if norm_new == "restaurants" and rid in ordered_restaurant_ids:
            skipped_ordered_rests += 1
            continue

        raw_menu = menus_by_restaurant.get(rid) or []
        eligible_dishes: list[tuple[tuple[int, int, int, float, int], dict[str, Any]]] = []
        for d_idx, item in enumerate(raw_menu):
            if not isinstance(item, dict):
                continue
            iid = str(item.get("id") or "").strip()
            if not iid:
                continue
            if norm_new == "dishes" and iid in ordered_item_ids:
                skipped_ordered_dishes += 1
                continue
            if not passes_hard_filters(item, effective_profile, open_restaurant_ids=open_restaurant_ids):
                reason = check_safety_conflict(item, effective_profile, check_availability=True, open_restaurant_ids=open_restaurant_ids)
                if reason and "unknown allergen" in reason.lower():
                    skipped_unknown_allergen = True
                elif reason and ("unavailable" in reason.lower() or "closed" in reason.lower()):
                    skipped_unavailable += 1
                else:
                    skipped_safety += 1
                continue
            price_paise = int(item.get("price_paise", 0))
            if max_price_paise is not None and price_paise > max_price_paise:
                skipped_max_price += 1
                continue
            if not _matches_requested_diet(item, post_filter_diet):
                continue

            is_over_budget = (
                effective_profile.budget_max_paise is not None
                and price_paise > effective_profile.budget_max_paise
            )
            budget_rank = 0 if is_over_budget else 1

            item_spice = str(item.get("spice") or "").strip().lower()
            s_tier = _spice_match_tier(item_spice, norm_spice)
            s_rank = _spice_rank(item_spice) or 0
            # When high spice is requested, prefer hot/extra_hot (tier 2) strictly first;
            # within tier 2, rank higher spice slightly ahead (extra_hot >= hot).
            score = 0.0
            if item.get("category") == "food":
                score += 1.0  # prefer food dishes over drinks
            if norm_mood is not None:
                hw = _MOOD_HEURISTIC_KEYWORDS.get(norm_mood, frozenset())
                if hw and _contains_any_word(_normalized_item_text(item), hw):
                    score += 0.8
            if item.get("is_featured") is True:
                score += 0.3
            if s_tier == 2:
                score += 2.0
            elif s_tier == 1:
                score += 0.5
            # Slight tie-break bonus for preferred/extra spice when high spice requested
            spice_order_key = s_rank if norm_spice == "high" else (2 if s_tier == 2 else s_tier)
            eligible_dishes.append(((budget_rank, s_tier, spice_order_key, score, -d_idx), item))

        if not eligible_dishes:
            continue

        # Count restaurants that pass all filters BEFORE excluding already-offered ones
        matching_if_not_excluded += 1
        if rid in excluded_restaurant_ids:
            skipped_already_offered += 1
            continue

        eligible_dishes.sort(key=lambda pair: pair[0], reverse=True)
        top_key = eligible_dishes[0][0]
        # Prefer restaurants with within-budget dishes and matching requested spice tier
        rest_key = (top_key[0], top_key[1], top_key[2], top_key[3], -r_idx)
        candidates.append((rest_key, rest, eligible_dishes))

    candidates.sort(key=lambda entry: entry[0], reverse=True)

    selected: list[RestaurantRecommendation] = []
    seen_cuisines: set[str] = set()
    skipped_same_cuisine = 0

    for _, rest, dish_entries in candidates:
        if len(selected) >= req_count:
            break
        c_key = _primary_cuisine_key(rest)
        if distinct_cuisines and c_key in seen_cuisines:
            skipped_same_cuisine += 1
            continue
        seen_cuisines.add(c_key)

        rid = str(rest.get("id") or "")
        suggestions: list[DishSuggestion] = []
        for _, item in dish_entries[:req_dishes]:
            iid = str(item.get("id") or "")
            item_price = int(item.get("price_paise", 0))
            is_over_budget = (
                effective_profile.budget_max_paise is not None
                and item_price > effective_profile.budget_max_paise
            )
            suggestions.append(
                DishSuggestion(
                    item_id=iid,
                    restaurant_id=rid,
                    name=str(item.get("name") or ""),
                    price_paise=item_price,
                    veg=bool(item.get("veg", True)),
                    diet=str(item.get("diet") or ("veg" if item.get("veg", True) else "non_veg")),
                    spice=str(item.get("spice") or "unknown"),
                    allergen_status=_allergen_status(item, effective_profile),
                    is_familiar=(iid in ordered_item_ids),
                    over_budget=is_over_budget,
                )
            )
        selected.append(
            RestaurantRecommendation(
                restaurant_id=rid,
                name=str(rest.get("name") or rid),
                cuisines=_cuisine_tuple(rest),
                dishes=tuple(suggestions),
            )
        )

    if len(selected) < req_count:
        if skipped_ordered_rests:
            reasons.append(f"excluded {skipped_ordered_rests} previously ordered restaurant(s)")
        if skipped_already_offered:
            reasons.append(f"excluded {skipped_already_offered} restaurant(s) already offered")
        if skipped_same_cuisine:
            reasons.append("only one restaurant picked per cuisine")
        if skipped_cuisine:
            reasons.append(f"filtered to cuisine '{cuisine}'")
        if skipped_ordered_dishes:
            reasons.append(f"excluded {skipped_ordered_dishes} previously ordered dish(es)")
        if skipped_unknown_allergen:
            reasons.append("some items had unknown allergen info and were excluded as unsafe")
        if skipped_unavailable:
            reasons.append("some items were unavailable")
        if skipped_max_price and max_price_paise is not None:
            limit_str = (
                str(max_price_paise // 100)
                if max_price_paise % 100 == 0
                else f"{max_price_paise / 100:.2f}".rstrip("0").rstrip(".")
            )
            reasons.append(f"filtered to dishes at or under {limit_str} rupees for this search")
        if skipped_safety:
            reasons.append("some items were filtered out by your diet, allergy, or dislike")

    all_already_offered = (
        len(selected) == 0
        and len(excluded_restaurant_ids) > 0
        and matching_if_not_excluded > 0
    )
    return RestaurantRecommendationResult(
        groups=tuple(selected),
        requested_count=req_count,
        matched_count=len(selected),
        reasons=tuple(reasons),
        all_matching_already_offered=all_already_offered,
    )


def build_pgvector_similarity_query(
    user_id: int,
    query_embedding: list[float],
    *,
    limit: int = 20,
) -> tuple[str, list[Any]]:
    """Build parameterized raw SQL for cosine similarity against dish_embeddings."""
    vector_literal = "[" + ",".join(f"{float(v):.8f}" for v in query_embedding) + "]"
    sql = (
        "SELECT dish_name, 1 - (embedding <=> $2::vector) AS similarity "
        "FROM dish_embeddings "
        "WHERE user_id = $1 "
        "ORDER BY embedding <=> $2::vector "
        "LIMIT $3"
    )
    return sql, [int(user_id), vector_literal, int(limit)]


async def query_dish_embeddings_pgvector(
    conn: Any,
    user_id: int,
    query_embedding: list[float],
    candidate_items: list[dict[str, Any]],
    *,
    limit: int = 20,
) -> dict[str, float]:
    """Execute raw pgvector SQL and map similarities by dish_text_hash(name, description)."""
    if conn is None or not query_embedding or not candidate_items:
        return {}
    sql, params = build_pgvector_similarity_query(user_id, query_embedding, limit=limit)
    try:
        rows = await conn.fetch(sql, *params)
    except Exception as exc:  # noqa: BLE001
        logger.warning("pgvector similarity query failed: %s", type(exc).__name__)
        return {}

    by_norm_name: dict[str, float] = {}
    for row in rows or []:
        dish_name = row["dish_name"] if isinstance(row, dict) else getattr(row, "dish_name", "")
        sim = row["similarity"] if isinstance(row, dict) else getattr(row, "similarity", 0.0)
        norm = _strip_control_and_invisible(str(dish_name)).lower()
        if norm:
            by_norm_name[norm] = max(0.0, min(1.0, float(sim)))

    scores: dict[str, float] = {}
    for item in candidate_items:
        name = str(item.get("name") or "")
        desc = str(item.get("description") or "")
        norm_name = _strip_control_and_invisible(name).lower()
        if norm_name in by_norm_name:
            scores[dish_text_hash(name, desc)] = by_norm_name[norm_name]
    return scores
