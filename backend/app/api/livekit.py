"""Hardened LiveKit access token endpoint."""

import hashlib
import hmac
import json
import logging
import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from livekit.api import (
    AccessToken,
    RoomAgentDispatch,
    RoomConfiguration,
    VideoGrants,
)
from pydantic import BaseModel, Field

from app.api.auth import AuthenticatedUser, get_current_user
from app.security import (
    daily_budget_store,
    get_client_ip,
    rate_limiter,
    require_csrf_protection,
    session_store,
)
from app.settings import settings

logger = logging.getLogger("speak2eat.livekit")
AGENT_NAME = "speak2eat-agent"

router = APIRouter(prefix="/api/livekit", tags=["livekit"])


class TokenResponse(BaseModel):
    """Response payload containing the LiveKit access token and connection URL."""

    token: str
    url: str
    room: str
    identity: str
    session_id: str


class ReleaseSessionRequest(BaseModel):
    """Payload to release a concurrent session slot on disconnect."""

    room: str = Field(min_length=1, max_length=128)


class InternalReleaseRequest(BaseModel):
    """Agent-initiated session slot release payload."""

    room: str = Field(min_length=1, max_length=128)
    user_id: str | None = None


class InternalBudgetRequest(BaseModel):
    """Agent-initiated daily token usage report."""

    user_id: str = Field(min_length=1, max_length=128)
    tokens: int = Field(ge=0, le=1_000_000)


class DailyBudgetResponse(BaseModel):
    """Current daily token usage and remaining status."""

    used: int
    limit: int
    exhausted: bool


def _verify_agent_secret(x_agent_secret: str | None) -> None:
    expected = settings.livekit_api_secret
    if not x_agent_secret or not hmac.compare_digest(
        hashlib.sha256(x_agent_secret.encode()).digest(),
        hashlib.sha256(expected.encode()).digest(),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid agent credentials",
        )


@router.post(
    "/token",
    response_model=TokenResponse,
    dependencies=[Depends(require_csrf_protection)],
)
def create_livekit_token(
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> TokenResponse:
    """Issue a short-lived, room-scoped LiveKit token for the authenticated user."""
    client_ip = get_client_ip(request)
    rate_limiter.check(
        f"livekit_ip:{client_ip}",
        limit=settings.livekit_ip_rate_limit,
        window_seconds=settings.livekit_ip_rate_window_seconds,
    )
    rate_limiter.check(
        f"livekit_user:{user.user_id}",
        limit=settings.livekit_token_rate_limit,
        window_seconds=settings.livekit_token_rate_window_seconds,
    )

    if daily_budget_store.get_usage(user.user_id) >= settings.max_user_daily_tokens:
        logger.info("BUDGET_DAILY_EXCEEDED user_id=%s", user.user_id)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Daily usage budget reached. Please try again tomorrow.",
        )

    room = f"s2e-{secrets.token_urlsafe(18)}"
    slot_ttl = settings.livekit_token_ttl_seconds + settings.max_session_duration_seconds
    if not session_store.acquire(
        room,
        ttl_seconds=slot_ttl,
        max_concurrent=settings.max_concurrent_sessions,
        user_id=user.user_id,
        max_per_user=settings.max_concurrent_sessions_per_user,
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Maximum concurrent voice sessions reached. Please try again shortly.",
        )

    dispatch_metadata = json.dumps(
        {"user_id": user.user_id, "session_id": user.session_id, "room": room}
    )

    token = (
        AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(user.user_id)
        .with_ttl(timedelta(seconds=settings.livekit_token_ttl_seconds))
        .with_grants(
            VideoGrants(
                room_join=True,
                room=room,
                can_publish=True,
                can_publish_sources=["microphone"],
                can_subscribe=True,
                can_publish_data=True,
            )
        )
        .with_room_config(
            RoomConfiguration(
                agents=[
                    RoomAgentDispatch(
                        agent_name=AGENT_NAME,
                        metadata=dispatch_metadata,
                    )
                ]
            )
        )
        .to_jwt()
    )

    return TokenResponse(
        token=token,
        url=settings.livekit_url,
        room=room,
        identity=user.user_id,
        session_id=user.session_id,
    )


@router.post(
    "/release",
    dependencies=[Depends(require_csrf_protection)],
)
def release_livekit_session(
    body: ReleaseSessionRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> dict[str, str]:
    """Release the user's concurrent-session slot when the room disconnects."""
    session_store.release(body.room, user_id=user.user_id)
    return {"status": "ok"}


@router.post("/internal/release")
def internal_release_session(
    body: InternalReleaseRequest,
    x_agent_secret: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    """Allow the voice agent worker to release a session slot on disconnect."""
    _verify_agent_secret(x_agent_secret)
    session_store.release(body.room, user_id=body.user_id)
    return {"status": "ok"}


@router.post("/internal/budget", response_model=DailyBudgetResponse)
def internal_record_budget(
    body: InternalBudgetRequest,
    x_agent_secret: Annotated[str | None, Header()] = None,
) -> DailyBudgetResponse:
    """Record token usage for a user and report whether the daily budget is exhausted."""
    _verify_agent_secret(x_agent_secret)
    used = daily_budget_store.add_tokens(body.user_id, body.tokens)
    limit = settings.max_user_daily_tokens
    exhausted = used >= limit
    if exhausted:
        logger.info("BUDGET_DAILY_EXCEEDED user_id=%s used=%d limit=%d", body.user_id, used, limit)
    return DailyBudgetResponse(used=used, limit=limit, exhausted=exhausted)
