"""Signed HttpOnly session cookie authentication for Speak2Eat."""

import logging
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel

from app.security import get_client_ip, rate_limiter
from app.settings import settings

logger = logging.getLogger("speak2eat.auth")
SESSION_COOKIE_NAME = "speak2eat_session"
_EPHEMERAL_SESSION_SECRET = secrets.token_urlsafe(32)
_EPHEMERAL_WARNED = False

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _get_signing_secret() -> str:
    """Return configured session secret or an ephemeral per-process secret in dev."""
    global _EPHEMERAL_WARNED
    if settings.session_secret:
        return settings.session_secret
    if not _EPHEMERAL_WARNED:
        logger.warning(
            "SESSION_SECRET is unset in dev; using an ephemeral per-process secret."
        )
        _EPHEMERAL_WARNED = True
    return _EPHEMERAL_SESSION_SECRET


class AuthenticatedUser(BaseModel):
    """Authenticated user identity extracted from the signed session cookie."""

    user_id: str
    session_id: str


def create_session_token(
    user_id: str,
    session_id: str,
    ttl_seconds: int | None = None,
) -> str:
    """Create a signed JWT for the session cookie."""
    now = datetime.now(UTC)
    ttl = ttl_seconds if ttl_seconds is not None else settings.session_ttl_seconds
    payload = {
        "sub": user_id,
        "sid": session_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl)).timestamp()),
    }
    return jwt.encode(payload, _get_signing_secret(), algorithm="HS256")


def verify_session_token(token: str) -> AuthenticatedUser:
    """Verify and decode a signed session cookie token."""
    try:
        claims = jwt.decode(
            token,
            _get_signing_secret(),
            algorithms=["HS256"],
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session",
        ) from exc

    user_id = claims.get("sub")
    session_id = claims.get("sid")
    if (
        not isinstance(user_id, str)
        or not user_id
        or not isinstance(session_id, str)
        or not session_id
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session claims",
        )
    return AuthenticatedUser(user_id=user_id, session_id=session_id)


def get_current_user(request: Request) -> AuthenticatedUser:
    """Require a valid signed session cookie on protected routes."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return verify_session_token(token)


def _is_localhost_request(request: Request) -> bool:
    """Return True only when the request targets localhost."""
    hostname = (request.url.hostname or "").lower()
    return hostname in {"localhost", "127.0.0.1", "::1"}


@router.post("/session", response_model=AuthenticatedUser)
def create_session(
    request: Request,
    response: Response,
) -> AuthenticatedUser:
    """Issue a signed HttpOnly SameSite=Lax session cookie with a server-generated user_id."""
    client_ip = get_client_ip(request)
    rate_limiter.check(
        f"auth_ip:{client_ip}",
        limit=settings.auth_ip_rate_limit,
        window_seconds=settings.auth_ip_rate_window_seconds,
    )
    rate_limiter.check(
        f"auth_ip_hour:{client_ip}",
        limit=settings.session_creation_hourly_limit_per_ip,
        window_seconds=3600,
    )

    user_id = f"user-{secrets.token_hex(6)}"
    session_id = f"sess-{secrets.token_hex(8)}"
    signed = create_session_token(user_id=user_id, session_id=session_id)

    secure_cookie = request.url.scheme == "https" or not _is_localhost_request(request)

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=signed,
        httponly=True,
        samesite="lax",
        secure=secure_cookie,
        max_age=settings.session_ttl_seconds,
        path="/",
    )
    return AuthenticatedUser(user_id=user_id, session_id=session_id)
