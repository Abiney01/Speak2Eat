"""Hardened LiveKit access token endpoint."""

import json
import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from livekit.api import (
    AccessToken,
    RoomAgentDispatch,
    RoomConfiguration,
    VideoGrants,
)
from pydantic import BaseModel

from app.api.auth import AuthenticatedUser, get_current_user
from app.security import get_client_ip, rate_limiter, session_store
from app.settings import settings

AGENT_NAME = "speak2eat-agent"

router = APIRouter(prefix="/api/livekit", tags=["livekit"])


class TokenResponse(BaseModel):
    """Response payload containing the LiveKit access token and connection URL."""

    token: str
    url: str
    room: str
    identity: str


@router.post("/token", response_model=TokenResponse)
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

    room = f"s2e-{secrets.token_urlsafe(18)}"
    if not session_store.acquire(
        room,
        ttl_seconds=settings.livekit_token_ttl_seconds,
        max_concurrent=settings.max_concurrent_sessions,
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Maximum concurrent voice sessions reached. Please try again shortly.",
        )

    dispatch_metadata = json.dumps(
        {"user_id": user.user_id, "session_id": user.session_id}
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
    )
