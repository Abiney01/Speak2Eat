"""Reply verification guard for spoken agent output."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Mapping
from typing import Any

from gate import render_cart_summary
from untrusted import sanitize_untrusted_text

logger = logging.getLogger("speak2eat.guard")

OFF_TOPIC_REPLY = (
    "I can help you browse restaurants, build your cart, and order food. "
    "What would you like to eat?"
)

_FOOD_CONTEXT_RE = re.compile(
    r"\b(food|eat|hungry|order|orders|ordered|menu|restaurant|dish|meal|breakfast|lunch|dinner|snack|"
    r"biryani|dosa|idli|vada|paneer|parotta|naan|tikka|masala|thali|coffee|tea|chai|"
    r"curry|rice|roti|pizza|burger|cart|checkout|price|rupees|rs|spice|veg|vegan|"
    r"non-veg|dessert|sweet|drink|beverage|usual|budget|recommend|suggest|"
    r"previous|past|history|last|preference|preferences|allergy|allergies|favorite|favourite)\b",
    re.IGNORECASE,
)

_OFF_TOPIC_RE = re.compile(
    r"\b(weather|forecast|temperature|rain|news|politics|election|president|prime minister|"
    r"stock\s*market|bitcoin|crypto|ethereum|python|javascript|typescript|java|c\+\+|"
    r"write\s+(?:me\s+)?(?:a\s+)?(?:code|script|poem|essay|story|song|email)|"
    r"solve\s+(?:this\s+)?(?:math|equation)|capital\s+of|who\s+won|cricket\s+score|"
    r"football\s+match|movie\s+review|translate\s+.+\s+to)\b",
    re.IGNORECASE,
)


def check_domain_guard(user_text: str) -> str | None:
    """Return a deterministic off-topic reply when user input is clearly non-food, else None."""
    if not user_text or _FOOD_CONTEXT_RE.search(user_text):
        return None
    if _OFF_TOPIC_RE.search(user_text):
        return OFF_TOPIC_REPLY
    return None


_PRICE_RE = re.compile(
    r"(?:rs\.?|rupees|inr|₹|total(?:\s+is|\s+of)?)[ \t]*(\d+(?:\.\d{1,2})?)"
    r"|(\d+(?:\.\d{1,2})?)[ \t]*(?:(?:rs\.?|rupees|inr)\b|₹)",
    re.IGNORECASE,
)
_BUDGET_FILTER_PREFIX_RE = re.compile(
    r"\b(?:under|below|less\s+than|up\s*to|within|budget\s+of|at\s+most|"
    r"max(?:imum)?|above|over|more\s+than)[ \t]+$",
    re.IGNORECASE,
)
_TOTAL_WORD_RE = re.compile(r"\btotal\b", re.IGNORECASE)
_CART_CLAIM_RE = re.compile(
    r"\b("
    r"in your cart"
    r"|your cart has"
    r"|cart total"
    r"|added .+ to (?:your )?cart"
    r"|(?:set|updated|changed) .+ to \d+"
    r"|now have \d+"
    r")\b",
    re.IGNORECASE,
)
_CART_SUMMARY_RE = re.compile(
    r"\b(in your cart|your cart has|cart total)\b",
    re.IGNORECASE,
)

_NUMBER_WORDS: dict[str, int] = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}


def _extract_stated_quantity(text_lower: str, item_name_lower: str) -> int | None:
    """Return an explicitly stated quantity adjacent to item_name_lower, or None."""
    # Allow matching the full name or a distinctive leading phrase (>= 2 words)
    variants = [item_name_lower]
    words = item_name_lower.split()
    if len(words) >= 2:
        variants.append(" ".join(words[:2]))
    for variant in variants:
        esc = re.escape(variant)
        # "<num> (x|of)? <item>"
        m_before = re.search(
            rf"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:x\s+|of\s+|more\s+)?{esc}\b",
            text_lower,
        )
        if m_before:
            raw = m_before.group(1)
            return int(raw) if raw.isdigit() else _NUMBER_WORDS[raw]
        # "<item> (x|to|=) <num>"
        m_after = re.search(
            rf"\b{esc}(?:[^.,;\n]{{0,24}}?)\s*(?:x\s*|to\s+|=\s*)(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b",
            text_lower,
        )
        if m_after:
            raw = m_after.group(1)
            return int(raw) if raw.isdigit() else _NUMBER_WORDS[raw]
    return None


def _item_mentioned(text_lower: str, item_name_lower: str) -> bool:
    """Return True if the full item name or its first two words appear in text_lower."""
    if item_name_lower in text_lower:
        return True
    words = item_name_lower.split()
    if len(words) >= 2 and " ".join(words[:2]) in text_lower:
        return True
    return False


_DEFERRED_ACTION_RE = re.compile(
    r"\b("
    r"i(?:'ll| will| am going to|'m going to)\s+(?:find|check|look|search|fetch|pull up|get|browse|see)\b"
    r"|let me\s+(?:find|check|look|search|fetch|pull up|get|browse|see)\b"
    r"|give me\s+(?:a|one)\s+(?:moment|second|sec)\b"
    r"|one\s+(?:moment|second|sec)\b"
    r"|hold on\b"
    r"|just a\s+(?:moment|second|sec)\b"
    r"|checking\s+(?:now|that|for you)\b"
    r"|searching\s+(?:now|that|for you)\b"
    r")",
    re.IGNORECASE,
)

_NON_VEG_ITEM_REQUEST_RE = re.compile(
    r"\b(chicken|mutton|lamb|beef|pork|fish|prawn|prawns|shrimp|crab|keema|meat)\b",
    re.IGNORECASE,
)
_EGG_ITEM_REQUEST_RE = re.compile(r"\b(egg|eggs|omelette|omelet)\b", re.IGNORECASE)


def looks_like_deferred_action(text: str) -> bool:
    """Return True if text promises to search/check/fetch (or asks to wait) as a standalone opener."""
    if not text or not text.strip():
        return False
    return bool(_DEFERRED_ACTION_RE.search(text.strip()))


def detect_diet_conflict_in_request(user_text: str, saved_diet: str | None) -> str | None:
    """Return a short conflict message if the user's request conflicts with their saved diet."""
    diet = (saved_diet or "").strip().lower()
    if not user_text or not diet:
        return None
    if diet in {"veg", "vegan", "jain"} and _NON_VEG_ITEM_REQUEST_RE.search(user_text):
        match = _NON_VEG_ITEM_REQUEST_RE.search(user_text)
        term = match.group(1).lower() if match else "non-veg"
        return (
            f"Note: the user's saved diet is {diet}, which conflicts with '{term}'. "
            f"Tell them right away and offer suitable {diet} options instead."
        )
    if diet == "veg" and _EGG_ITEM_REQUEST_RE.search(user_text):
        return (
            "Note: the user's saved diet is veg, which conflicts with egg items. "
            "Tell them right away and offer suitable veg options instead."
        )
    if diet == "eggetarian" and _NON_VEG_ITEM_REQUEST_RE.search(user_text):
        match = _NON_VEG_ITEM_REQUEST_RE.search(user_text)
        term = match.group(1).lower() if match else "meat"
        return (
            f"Note: the user's saved diet is eggetarian, which conflicts with '{term}'. "
            "Tell them right away and offer suitable vegetarian or egg options instead."
        )
    return None


def _match_dish_price(
    clause_before: str,
    dish_prices: Mapping[str, float],
) -> tuple[str, float] | None:
    """Return (dish_name, expected_price) for the rightmost/longest known dish in clause_before."""
    lowered = clause_before.lower()
    best: tuple[int, int, str, float] | None = None
    for name, price in dish_prices.items():
        norm = name.strip().lower()
        if not norm:
            continue
        idx = lowered.rfind(norm)
        if idx == -1:
            continue
        end = idx + len(norm)
        before_ok = idx == 0 or not lowered[idx - 1].isalnum()
        after_ok = end == len(lowered) or not lowered[end].isalnum()
        if not (before_ok and after_ok):
            continue
        candidate = (end, len(norm), norm, float(price))
        if best is None or candidate[:2] > best[:2]:
            best = candidate
    if best is None:
        return None
    return best[2], best[3]


def _resolve_reply_dish_prices(
    reply_text: str,
    allowed_dish_prices: Mapping[str, float] | None,
    allowed_dish_prices_by_restaurant: Mapping[str, Mapping[str, float]] | None,
    restaurant_names: Mapping[str, str] | None,
    active_restaurant_id: str | None,
) -> dict[str, float]:
    """Build the dish-name -> price map scoped to the restaurant referenced in reply_text."""
    resolved: dict[str, float] = {}
    if allowed_dish_prices:
        for k, v in allowed_dish_prices.items():
            key = str(k).strip().lower()
            if key:
                resolved[key] = float(v)
    if not allowed_dish_prices_by_restaurant:
        return resolved

    lowered_reply = reply_text.lower()
    matched_rids: list[str] = []
    if restaurant_names:
        for rid, rname in restaurant_names.items():
            norm_rname = str(rname).strip().lower()
            if norm_rname and norm_rname in lowered_reply and rid in allowed_dish_prices_by_restaurant:
                matched_rids.append(rid)

    if len(matched_rids) == 1:
        scoped = allowed_dish_prices_by_restaurant[matched_rids[0]]
        for k, v in scoped.items():
            key = str(k).strip().lower()
            if key:
                resolved[key] = float(v)
        return resolved

    if active_restaurant_id and active_restaurant_id in allowed_dish_prices_by_restaurant:
        scoped = allowed_dish_prices_by_restaurant[active_restaurant_id]
        for k, v in scoped.items():
            key = str(k).strip().lower()
            if key:
                resolved[key] = float(v)
        return resolved

    return resolved


def verify_spoken_reply(
    reply_text: str,
    cart: dict[str, Any],
    *,
    flagged_texts: Iterable[str] = (),
    allowed_prices: Iterable[float] = (),
    allowed_dish_prices: Mapping[str, float] | None = None,
    allowed_dish_prices_by_restaurant: Mapping[str, Mapping[str, float]] | None = None,
    restaurant_names: Mapping[str, str] | None = None,
    active_restaurant_id: str | None = None,
) -> str:
    """Verify a spoken reply against the fetched cart and flagged untrusted fields.

    Replaces replies that state a mismatched total, claim an item not in the cart,
    or echo flagged untrusted text verbatim. Menu/tool dish prices are checked
    before the cart-total shortcut and accepted only when paired with the matching
    dish name on the same line/clause (scoped by restaurant when available).
    """
    for raw_flagged in flagged_texts:
        if raw_flagged and raw_flagged.lower() in reply_text.lower():
            logger.warning("Replaced unverified reply reason=flagged_untrusted_text")
            return render_cart_summary(cart) if cart.get("items") else "Let me check that again for you."

    _, reply_flagged = sanitize_untrusted_text(
        reply_text, field="reply", max_length=400
    )
    if reply_flagged:
        logger.warning("Replaced unverified reply reason=reply_injection_flagged")
        return render_cart_summary(cart) if cart.get("items") else "Let me check that again for you."

    if "total_paise" in cart:
        cart_total = float(cart["total_paise"]) / 100.0
    else:
        cart_total = float(cart.get("total", 0))
    cart_items = cart.get("items", [])
    claims_cart = bool(_CART_CLAIM_RE.search(reply_text))
    allowed_price_list = [float(p) for p in allowed_prices]
    dish_price_map = _resolve_reply_dish_prices(
        reply_text,
        allowed_dish_prices,
        allowed_dish_prices_by_restaurant,
        restaurant_names,
        active_restaurant_id,
    )

    prev_price_end = 0
    for match in _PRICE_RE.finditer(reply_text):
        stated = float(match.group(1) or match.group(2))
        line_start = reply_text.rfind("\n", 0, match.start()) + 1
        clause_start = max(line_start, prev_price_end)
        clause_before = reply_text[clause_start : match.start()]
        prev_price_end = match.end()

        if not claims_cart and dish_price_map:
            matched_dish = _match_dish_price(clause_before, dish_price_map)
            if matched_dish is not None:
                _, expected_price = matched_dish
                if abs(stated - expected_price) <= 0.01:
                    continue
                logger.warning("Replaced unverified reply reason=dish_price_mismatch")
                return render_cart_summary(cart)

        if (
            not claims_cart
            and _BUDGET_FILTER_PREFIX_RE.search(clause_before)
            and not _TOTAL_WORD_RE.search(clause_before)
        ):
            continue

        if abs(stated - cart_total) <= 0.01:
            continue
        if claims_cart:
            logger.warning("Replaced unverified reply reason=cart_claim_price_mismatch")
            return render_cart_summary(cart)
        if not claims_cart and any(abs(stated - p) <= 0.01 for p in allowed_price_list):
            continue
        logger.warning("Replaced unverified reply reason=unmatched_price")
        return render_cart_summary(cart)

    if claims_cart:
        if not cart_items:
            logger.warning("Replaced unverified reply reason=cart_claim_empty_cart")
            return render_cart_summary(cart)
        lowered = reply_text.lower()
        real_items = [
            (str(item.get("name", "")).strip().lower(), int(item.get("quantity", 1)))
            for item in cart_items
            if str(item.get("name", "")).strip()
        ]
        mentioned_items = [
            (name, qty) for name, qty in real_items if _item_mentioned(lowered, name)
        ]
        if not mentioned_items:
            logger.warning("Replaced unverified reply reason=cart_claim_item_not_in_cart")
            return render_cart_summary(cart)
        # Full cart summaries must mention every item currently in the cart.
        if _CART_SUMMARY_RE.search(reply_text) and len(mentioned_items) < len(real_items):
            logger.warning("Replaced unverified reply reason=cart_claim_incomplete_summary")
            return render_cart_summary(cart)
        # Every mentioned item with an explicit quantity must match the real cart quantity.
        for name, real_qty in mentioned_items:
            stated_qty = _extract_stated_quantity(lowered, name)
            if stated_qty is not None and stated_qty != real_qty:
                logger.warning("Replaced unverified reply reason=cart_claim_wrong_quantity")
                return render_cart_summary(cart)

    return reply_text
