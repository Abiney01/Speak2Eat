"""Two-stage dish recommender: hard safety/budget filters + personalized ranking."""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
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


def passes_hard_filters(
    item: dict[str, Any],
    profile: TasteProfile,
    *,
    open_restaurant_ids: set[str] | frozenset[str] | None = None,
) -> bool:
    """Stage 1: return True iff item satisfies availability, budget, diet, allergies, and dislikes."""
    if not isinstance(item, dict):
        return False

    # 1. Availability
    if (
        item.get("available") is False
        or item.get("is_available") is False
        or item.get("in_stock") is False
        or item.get("restaurant_open") is False
    ):
        return False
    rest_id = str(item.get("restaurant_id") or "")
    if open_restaurant_ids is not None and rest_id not in open_restaurant_ids:
        return False

    # 2. Budget
    price_paise = item.get("price_paise")
    if isinstance(price_paise, bool) or not isinstance(price_paise, int) or price_paise < 0:
        return False
    if profile.budget_max_paise is not None and price_paise > profile.budget_max_paise:
        return False
    if profile.budget_min_paise is not None and price_paise < profile.budget_min_paise:
        return False

    text = _normalized_item_text(item)
    raw_tags = item.get("tags") or []
    tag_set = (
        {str(t).strip().lower() for t in raw_tags}
        if isinstance(raw_tags, (list, tuple))
        else set()
    )
    item_diet = str(item.get("diet") or "").strip().lower()
    is_veg = item.get("veg")

    # 3. Diet
    diet = (profile.diet or "").strip().lower()
    if diet in {"veg", "vegan", "jain"}:
        if is_veg is False or item_diet in {"non_veg", "eggetarian"}:
            return False
        if _contains_any_word(text, _NON_VEG_KEYWORDS):
            return False
        if (
            diet == "vegan"
            and "vegan" not in tag_set
            and item_diet != "vegan"
            and _contains_any_word(text, _VEGAN_EXCLUDED_KEYWORDS)
        ):
            return False
        if (
            diet == "jain"
            and "jain" not in tag_set
            and item_diet != "jain"
            and _contains_any_word(text, _JAIN_EXCLUDED_KEYWORDS)
        ):
            return False
    elif diet == "eggetarian":
        if _contains_any_word(text, _NON_VEG_KEYWORDS):
            return False
        if is_veg is False and item_diet != "eggetarian" and not _contains_any_word(
            text, _ALLERGEN_KEYWORDS["eggs"]
        ):
            return False

    # 4. Allergies
    raw_allergens = item.get("allergens") or []
    item_allergens = (
        {str(a).strip().lower() for a in raw_allergens}
        if isinstance(raw_allergens, (list, tuple))
        else set()
    )
    for allergy in profile.allergies:
        norm_allergy = allergy.strip().lower()
        if not norm_allergy:
            continue
        if norm_allergy in item_allergens:
            return False
        keywords = _ALLERGEN_KEYWORDS.get(norm_allergy)
        if keywords and _contains_any_word(text, keywords):
            return False

    # 5. Dislikes
    for dislike in profile.dislikes:
        if _contains_phrase(text, dislike):
            return False

    return True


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


def rank_menu_items(
    eligible_items: list[dict[str, Any]],
    profile: TasteProfile,
    *,
    mood: str | None = None,
    similarity_scores: dict[str, float] | None = None,
    limit: int = MAX_RECOMMENDATIONS,
) -> list[Recommendation]:
    """Stage 2: rank already-filtered items and return at most `limit` (<= 2) suggestions."""
    if not eligible_items or limit <= 0:
        return []
    capped_limit = min(limit, MAX_RECOMMENDATIONS)
    norm_mood = mood.strip().lower() if isinstance(mood, str) else None
    if norm_mood not in ALLOWED_MOOD_TAGS:
        norm_mood = None

    fav_rest_ids = {r.restaurant_id for r in profile.favorite_restaurants}
    fav_dish_by_id: dict[str, FavoriteDishRef] = {d.item_id: d for d in profile.favorite_dishes}
    mood_dish_by_id: dict[str, MoodDishRef] = {}
    if norm_mood:
        for md in profile.mood_dishes:
            if md.mood_tag.strip().lower() == norm_mood:
                mood_dish_by_id[md.item_id] = md

    sim_map = similarity_scores or {}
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

        # Favorite dish + order count
        fav_dish = fav_dish_by_id.get(item_id)
        if fav_dish is not None:
            count = max(0, fav_dish.order_count)
            boost = 3.0 + min(count, 10) * 0.5
            total_score += boost
            if count >= 2:
                signals.append((boost, f"ordered_{count}_times"))
            elif count == 1:
                signals.append((boost, "ordered_before"))
            else:
                signals.append((boost, "favorite_dish"))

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

        # Embedding similarity (keyed by dish text hash or item_id)
        text_hash = dish_text_hash(name, desc)
        sim = sim_map.get(text_hash, sim_map.get(item_id, 0.0))
        if isinstance(sim, (int, float)) and sim > 0.0:
            s_boost = min(max(float(sim), 0.0), 1.0) * 2.0
            total_score += s_boost
            signals.append((s_boost, "matches_taste"))

        if signals:
            signals.sort(key=lambda pair: pair[0], reverse=True)
            reason_code = signals[0][1]
        else:
            reason_code = "popular_pick"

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
                ),
            )
        )

    scored.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
    return [entry[2] for entry in scored[:capped_limit]]


def recommend_dishes(
    menu_items: list[dict[str, Any]],
    profile: TasteProfile,
    *,
    mood: str | None = None,
    open_restaurant_ids: set[str] | frozenset[str] | None = None,
    similarity_scores: dict[str, float] | None = None,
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
        limit=limit,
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
