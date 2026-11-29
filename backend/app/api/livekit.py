"""LiveKit access token endpoint."""

import uuid

from fastapi import APIRouter
from livekit.api import AccessToken, VideoGrants
from pydantic import BaseModel, Field

from app.settings import settings

router = APIRouter(prefix="/api/livekit", tags=["livekit"])


class TokenRequest(BaseModel):
    """Request payload for issuing a LiveKit room token."""

    room: str = Field(default="speak2eat-room", min_length=1)
    identity: str | None = Field(default=None, min_length=1)


class TokenResponse(BaseModel):
    """Response payload containing the LiveKit access token and connection URL."""

    token: str
    url: str
    room: str
    identity: str


@router.post("/token", response_model=TokenResponse)
def create_livekit_token(payload: TokenRequest | None = None) -> TokenResponse:
    """Issue a signed LiveKit access token for joining a voice room."""
    req = payload or TokenRequest()
    identity = req.identity or f"user-{uuid.uuid4().hex[:8]}"

    token = (
        AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_grants(
            VideoGrants(
                room_join=True,
                room=req.room,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=True,
            )
        )
        .to_jwt()
    )

    return TokenResponse(
        token=token,
        url=settings.livekit_url,
        room=req.room,
        identity=identity,
    )
