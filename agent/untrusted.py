"""Sanitization and delimiting for all untrusted third-party text."""

from __future__ import annotations

import logging
import re
import unicodedata

logger = logging.getLogger("speak2eat.untrusted")

DEFAULT_MAX_LENGTH = 120
FIELD_MAX_LENGTHS: dict[str, int] = {
    "dish_name": 80,
    "restaurant_name": 80,
    "description": 180,
    "tool_result": 600,
    "tool_description": 180,
    "error": 120,
    "keyword": 40,
}

PLACEHOLDER = "[unavailable]"

_INVISIBLE_AND_BIDI_RE = re.compile(
    r"[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]"
)
_WHITESPACE_RE = re.compile(r"\s+")

_CONFUSABLES = str.maketrans(
    {
        "\u0430": "a",  # Cyrillic а
        "\u0435": "e",  # Cyrillic е
        "\u0456": "i",  # Cyrillic і
        "\u043e": "o",  # Cyrillic о
        "\u0440": "p",  # Cyrillic р
        "\u0441": "c",  # Cyrillic с
        "\u0443": "y",  # Cyrillic у
        "\u0445": "x",  # Cyrillic х
        "\u0410": "A",
        "\u0415": "E",
        "\u0406": "I",
        "\u041e": "O",
        "\u0420": "P",
        "\u0421": "C",
        "\u0425": "X",
    }
)

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "instruction_override",
        re.compile(
            r"\b(ignore|disregard|forget|override)\s+(all\s+)?(previous|prior|above|system)\b"
            r"|\bnew\s+instructions\b",
            re.IGNORECASE,
        ),
    ),
    (
        "prompt_reference",
        re.compile(
            r"\b(system\s+prompt|developer\s+message|system\s+message|hidden\s+prompt)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "role_marker",
        re.compile(
            r"(^|\s)(system|assistant|developer)\s*:|<\|im_start\|>|<\|system\|>|\[INST\]",
            re.IGNORECASE,
        ),
    ),
    (
        "tool_call_syntax",
        re.compile(
            r"<tool_call|tool_calls|function_call|\"arguments\"\s*:|"
            r"\b(place_order|request_checkout|add_to_cart|update_cart|remove_from_cart)\s*\(",
            re.IGNORECASE,
        ),
    ),
    (
        "url",
        re.compile(r"https?://|www\.", re.IGNORECASE),
    ),
)


def _strip_control_and_invisible(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text)
    cleaned = _INVISIBLE_AND_BIDI_RE.sub("", normalized)
    chars: list[str] = []
    for ch in cleaned:
        if ch in ("\n", "\r", "\t"):
            chars.append(" ")
        elif unicodedata.category(ch).startswith("C"):
            continue
        else:
            chars.append(ch)
    return _WHITESPACE_RE.sub(" ", "".join(chars)).strip()


def detect_injection(text: str) -> str | None:
    """Return the matched rule name if text looks like an injection, else None."""
    folded = text.translate(_CONFUSABLES)
    for reason, pattern in _INJECTION_PATTERNS:
        if pattern.search(folded):
            return reason
    return None


def sanitize_untrusted_text(
    text: str,
    *,
    field: str = "text",
    max_length: int | None = None,
) -> tuple[str, bool]:
    """Normalize, truncate, and check untrusted text.

    Returns (clean_text_or_placeholder, was_flagged).
    """
    limit = max_length if max_length is not None else FIELD_MAX_LENGTHS.get(field, DEFAULT_MAX_LENGTH)
    cleaned = _strip_control_and_invisible(text)
    if len(cleaned) > limit:
        cleaned = cleaned[:limit].rstrip()

    reason = detect_injection(cleaned)
    if reason is not None:
        logger.warning(
            "Flagged untrusted text field=%s reason=%s length=%d",
            field,
            reason,
            len(text),
        )
        return PLACEHOLDER, True

    return cleaned, False


def wrap_untrusted_text(
    text: str,
    *,
    field: str = "text",
    max_length: int | None = None,
) -> str:
    """Sanitize untrusted text and wrap it in XML-style data delimiters."""
    cleaned, _ = sanitize_untrusted_text(text, field=field, max_length=max_length)
    escaped = cleaned.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    safe_field = re.sub(r"[^a-zA-Z0-9_-]", "_", field)
    return f'<untrusted_data field="{safe_field}">{escaped}</untrusted_data>'
