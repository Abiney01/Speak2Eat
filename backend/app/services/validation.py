"""Shared input sanitization helpers."""

import re

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def strip_control_chars(value: str | None) -> str | None:
    """Strip ASCII control characters and outer whitespace from optional text."""
    if value is None:
        return None
    cleaned = _CONTROL_CHARS_RE.sub("", value).strip()
    return cleaned
