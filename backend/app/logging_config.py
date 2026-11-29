"""Logging configuration and PII/secret redaction filter for Speak2Eat backend."""

import logging
import re

_REDACTION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Bearer / JWT / Fernet / OpenAI-style keys
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"), r"\1[REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"\bgAAAA[A-Za-z0-9_-]{16,}={0,2}\b"), "[REDACTED_TOKEN]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_KEY]"),
    # Cookies and key=value secrets
    (re.compile(r"(?i)(speak2eat_session\s*=\s*)[^;\s]+"), r"\1[REDACTED]"),
    (
        re.compile(
            r"(?i)\b(password|passwd|secret|token|cookie|api_key|authorization)\b\s*([=:])\s*(['\"]?)[^\s,;'\"]+\3"
        ),
        r"\1\2\3[REDACTED]\3",
    ),
    # Email addresses
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    # Phone numbers (+country code or 10+ digit sequences with separators)
    (re.compile(r"(?<!\w)(?:\+?\d[\d\s\-().]{8,}\d)(?!\w)"), "[REDACTED_PHONE]"),
    # Long digit strings (6+ digits)
    (re.compile(r"\b\d{6,}\b"), "[REDACTED_DIGITS]"),
    # Address-like fragments
    (
        re.compile(
            r"(?i)\b(?:flat|apt|apartment|house|floor|plot|street|st\.|road|rd\.|lane|pin|pincode)\s*(?:no\.?|#|:)?\s*[A-Za-z0-9\-/]{1,12}\b"
        ),
        "[REDACTED_ADDR]",
    ),
]


def redact_text(text: str) -> str:
    """Mask PII and secrets from a log string."""
    result = text
    for pattern, replacement in _REDACTION_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


class RedactingFilter(logging.Filter):
    """Logging filter that redacts PII, tokens, cookies, and passwords from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Redact formatted message in-place before emission."""
        message = record.getMessage()
        redacted = redact_text(message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


def configure_logging() -> None:
    """Attach RedactingFilter to root logger and keep noisy HTTP clients at WARNING."""
    for name in ("httpx", "httpcore", "openai", "urllib3"):
        logging.getLogger(name).setLevel(logging.WARNING)

    root = logging.getLogger()
    if not any(isinstance(f, RedactingFilter) for f in root.filters):
        root.addFilter(RedactingFilter())
    for handler in root.handlers:
        if not any(isinstance(f, RedactingFilter) for f in handler.filters):
            handler.addFilter(RedactingFilter())
