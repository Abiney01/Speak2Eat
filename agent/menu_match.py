"""Match stored/history items against a live restaurant menu."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Literal

DEFAULT_FUZZY_THRESHOLD = 0.72

MatchStatus = Literal["exact", "fuzzy", "unavailable"]


def normalize_dish_name(raw: str) -> str:
    """NFKC-normalize, strip punctuation/control chars, lowercase, and collapse spaces."""
    if not isinstance(raw, str):
        return ""
    norm = unicodedata.normalize("NFKC", raw)
    no_ctrl = "".join(ch for ch in norm if unicodedata.category(ch)[0] != "C")
    cleaned = re.sub(r"[^a-z0-9\s]", " ", no_ctrl.lower())
    return " ".join(cleaned.split())


def _is_available(item: dict[str, Any]) -> bool:
    return not (
        item.get("available") is False
        or item.get("is_available") is False
        or item.get("in_stock") is False
    )


def match_menu_item(
    stored_item: dict[str, Any],
    live_menu: list[dict[str, Any]],
    *,
    restaurant_id: str | None = None,
    fuzzy_threshold: float = DEFAULT_FUZZY_THRESHOLD,
) -> dict[str, Any]:
    """Match a stored item against a live menu for the same restaurant.

    Order:
    1. Exact item id (`itemId` or `item_id` or `id`)
    2. Normalized name match (exact or fuzzy >= `fuzzy_threshold`) within the same restaurant
    3. Otherwise `"unavailable"`

    Returns ``{"status": "exact" | "fuzzy" | "unavailable", "menu_item": dict | None, "score": float}``.
    Fuzzy hits require a spoken "Did you mean X?" confirmation before touching the cart.
    """
    target_id = str(
        stored_item.get("itemId")
        or stored_item.get("item_id")
        or stored_item.get("id")
        or ""
    ).strip()
    target_name = str(stored_item.get("name") or "").strip()
    target_norm = normalize_dish_name(target_name)
    target_rest = str(
        restaurant_id
        or stored_item.get("restaurantId")
        or stored_item.get("restaurant_id")
        or ""
    ).strip()

    scoped_menu = [
        item
        for item in live_menu
        if isinstance(item, dict)
        and (
            not target_rest
            or not item.get("restaurant_id")
            or str(item.get("restaurant_id")) == target_rest
        )
    ]

    # 1. Exact item ID
    if target_id:
        for item in scoped_menu:
            live_id = str(item.get("id") or item.get("item_id") or "").strip()
            if live_id == target_id:
                if not _is_available(item):
                    return {"status": "unavailable", "menu_item": None, "score": 0.0}
                return {"status": "exact", "menu_item": item, "score": 1.0}

    # 2. Normalized name match (exact normalized name -> fuzzy score >= threshold)
    if target_norm:
        best_item: dict[str, Any] | None = None
        best_score = 0.0
        for item in scoped_menu:
            if not _is_available(item):
                continue
            cand_norm = normalize_dish_name(str(item.get("name") or ""))
            if not cand_norm:
                continue
            if cand_norm == target_norm:
                return {"status": "fuzzy", "menu_item": item, "score": 1.0}
            score = SequenceMatcher(None, target_norm, cand_norm).ratio()
            # Boost containment slightly when one is a clear substring of the other
            if target_norm in cand_norm or cand_norm in target_norm:
                score = max(score, min(len(target_norm), len(cand_norm)) / max(len(target_norm), len(cand_norm)))
            if score > best_score:
                best_score = score
                best_item = item

        if best_item is not None and best_score >= fuzzy_threshold:
            return {
                "status": "fuzzy",
                "menu_item": best_item,
                "score": round(best_score, 4),
            }

    return {"status": "unavailable", "menu_item": None, "score": 0.0}
