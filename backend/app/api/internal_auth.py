"""Shared FastAPI dependency for internal voice-agent authentication."""

import hashlib
import hmac
from typing import Annotated

from fastapi import Header, HTTPException, status

from app.settings import settings


def verify_agent_secret(x_agent_secret: Annotated[str | None, Header()] = None) -> None:
    """Validate X-Agent-Secret using constant-time digest comparison (never logs secrets)."""
    expected = settings.agent_internal_secret.get_secret_value()
    provided = x_agent_secret.strip() if x_agent_secret else ""
    if not expected or not provided or not hmac.compare_digest(
        hashlib.sha256(provided.encode()).digest(),
        hashlib.sha256(expected.encode()).digest(),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid agent credentials",
        )
