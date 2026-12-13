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
    r"\b(food|eat|hungry|order|menu|restaurant|dish|meal|breakfast|lunch|dinner|snack|"
    r"biryani|dosa|idli|vada|paneer|parotta|naan|tikka|masala|thali|coffee|tea|chai|"
    r"curry|rice|roti|pizza|burger|cart|checkout|price|rupees|rs|spice|veg|vegan|"
    r"non-veg|dessert|sweet|drink|beverage|usual|budget|recommend|suggest)\b",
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
    r"\b(in your cart|your cart has|cart total|added .+ to (?:your )?cart)\b",
    re.IGNORECASE,
)


def verify_spoken_reply(
    reply_text: str,
    cart: dict[str, Any],
    *,
    flagged_texts: Iterable[str] = (),
) -> str:
    """Verify a spoken reply against the fetched cart and flagged untrusted fields.

    Replaces replies that state a mismatched total, claim an item not in the cart,
    or echo flagged untrusted text verbatim.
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

    for match in _PRICE_RE.finditer(reply_text):
        stated = float(match.group(1))
        if abs(stated - cart_total) > 0.01:
            return render_cart_summary(cart)

    if _CART_CLAIM_RE.search(reply_text):
        if not cart_names:
            return render_cart_summary(cart)
        lowered = reply_text.lower()
        if not any(name in lowered for name in cart_names):
            return render_cart_summary(cart)

    return reply_text
