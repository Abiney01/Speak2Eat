"""Reply verification guard for spoken agent output."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from gate import render_cart_summary
from untrusted import sanitize_untrusted_text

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
    r"(?:rs\.?|rupees|inr|₹|total(?:\s+is|\s+of)?)\s*(\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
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


def verify_spoken_reply(
    reply_text: str,
    cart: dict[str, Any],
    *,
    flagged_texts: Iterable[str] = (),
    allowed_prices: Iterable[float] = (),
) -> str:
    """Verify a spoken reply against the fetched cart and flagged untrusted fields.

    Replaces replies that state a mismatched total, claim an item not in the cart,
    or echo flagged untrusted text verbatim. Historical/tool prices in `allowed_prices`
    are permitted only when they match a tool result from the current turn and the reply
    is not claiming a cart total.
    """
    for raw_flagged in flagged_texts:
        if raw_flagged and raw_flagged.lower() in reply_text.lower():
            return render_cart_summary(cart) if cart.get("items") else "Let me check that again for you."

    _, reply_flagged = sanitize_untrusted_text(
        reply_text, field="reply", max_length=400
    )
    if reply_flagged:
        return render_cart_summary(cart) if cart.get("items") else "Let me check that again for you."

    if "total_paise" in cart:
        cart_total = float(cart["total_paise"]) / 100.0
    else:
        cart_total = float(cart.get("total", 0))
    cart_items = cart.get("items", [])
    cart_names = [str(item.get("name", "")).strip().lower() for item in cart_items if item.get("name")]
    claims_cart = bool(_CART_CLAIM_RE.search(reply_text))
    allowed_price_list = [float(p) for p in allowed_prices]

    for match in _PRICE_RE.finditer(reply_text):
        stated = float(match.group(1))
        if abs(stated - cart_total) <= 0.01:
            continue
        if not claims_cart and any(abs(stated - p) <= 0.01 for p in allowed_price_list):
            continue
        return render_cart_summary(cart)

    if claims_cart:
        if not cart_items:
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
            return render_cart_summary(cart)
        # Full cart summaries must mention every item currently in the cart.
        if _CART_SUMMARY_RE.search(reply_text) and len(mentioned_items) < len(real_items):
            return render_cart_summary(cart)
        # Every mentioned item with an explicit quantity must match the real cart quantity.
        for name, real_qty in mentioned_items:
            stated_qty = _extract_stated_quantity(lowered, name)
            if stated_qty is not None and stated_qty != real_qty:
                return render_cart_summary(cart)

    return reply_text
