"""Email + password authentication and signed HttpOnly session cookies."""

import logging
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field

from app.db.account_repositories import (
    get_address_repository,
    get_favorite_repository,
    get_order_repository,
    get_preference_repository,
    get_provider_connection_repository,
)
from app.db.repositories import DuplicateEmailError, get_user_repository
from app.security import (
    clear_user_redis_keys,
    get_client_ip,
    rate_limiter,
    require_csrf_protection,
)
from app.settings import settings

logger = logging.getLogger("speak2eat.auth")
SESSION_COOKIE_NAME = "speak2eat_session"
_EPHEMERAL_SESSION_SECRET = secrets.token_urlsafe(32)
_EPHEMERAL_WARNED = False

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _get_signing_secrets() -> list[str]:
    """Return ordered session secrets (first signs, all verify during rollover)."""
    global _EPHEMERAL_WARNED
    configured = settings.get_session_secrets()
    if configured:
        return configured
    if not _EPHEMERAL_WARNED:
        logger.warning(
            "SESSION_SECRET is unset in dev; using an ephemeral per-process secret."
        )
        _EPHEMERAL_WARNED = True
    return [_EPHEMERAL_SESSION_SECRET]


def _get_signing_secret() -> str:
    """Return the primary (newest) session signing secret."""
    return _get_signing_secrets()[0]


def _get_password_hasher() -> PasswordHasher:
    """Build an Argon2id PasswordHasher from current settings."""
    return PasswordHasher(
        time_cost=settings.argon2_time_cost,
        memory_cost=settings.argon2_memory_cost,
        parallelism=settings.argon2_parallelism,
        type=Type.ID,
    )


_DUMMY_PASSWORD_HASH = PasswordHasher(
    time_cost=1,
    memory_cost=16384,
    parallelism=1,
    type=Type.ID,
).hash("dummy-timing-password-0000")


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _format_user_id(numeric_id: int) -> str:
    return f"user-{numeric_id}"


class RegisterRequest(BaseModel):
    """Registration payload."""

    email: EmailStr
    password: str = Field(min_length=10, max_length=128)


class LoginRequest(BaseModel):
    """Login payload."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class AuthUserResponse(BaseModel):
    """Public authenticated user details returned to the frontend."""

    user_id: str
    email: str


class AuthenticatedUser(BaseModel):
    """Authenticated user identity extracted from the signed session cookie."""

    user_id: str
    numeric_user_id: int
    email: str
    session_id: str
    session_version: int


def create_session_token(
    user_id: str,
    numeric_user_id: int,
    session_id: str,
    session_version: int,
    ttl_seconds: int | None = None,
) -> str:
    """Create a signed JWT for the session cookie."""
    now = datetime.now(UTC)
    ttl = ttl_seconds if ttl_seconds is not None else settings.session_ttl_seconds
    payload = {
        "sub": user_id,
        "uid": numeric_user_id,
        "sid": session_id,
        "sv": session_version,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl)).timestamp()),
    }
    return jwt.encode(payload, _get_signing_secret(), algorithm="HS256")


def _decode_session_claims(token: str) -> tuple[str, int, str, int]:
    """Decode and validate structural claims of a session JWT across configured secrets."""
    claims: dict[str, object] | None = None
    last_exc: jwt.PyJWTError | None = None
    for secret in _get_signing_secrets():
        try:
            claims = jwt.decode(token, secret, algorithms=["HS256"])
            break
        except jwt.PyJWTError as exc:
            last_exc = exc

    if claims is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session",
        ) from last_exc

    user_id = claims.get("sub")
    numeric_user_id = claims.get("uid")
    session_id = claims.get("sid")
    session_version = claims.get("sv")
    if (
        not isinstance(user_id, str)
        or not user_id
        or not isinstance(numeric_user_id, int)
        or isinstance(numeric_user_id, bool)
        or not isinstance(session_id, str)
        or not session_id
        or not isinstance(session_version, int)
        or isinstance(session_version, bool)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session claims",
        )
    return user_id, numeric_user_id, session_id, session_version


async def get_current_user(request: Request) -> AuthenticatedUser:
    """Require a valid signed session cookie matching the user's current session_version."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    user_id, numeric_user_id, session_id, session_version = _decode_session_claims(
        token
    )
    user = await get_user_repository().get_by_id(numeric_user_id)
    if user is None or user.session_version != session_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session",
        )

    return AuthenticatedUser(
        user_id=user_id,
        numeric_user_id=user.id,
        email=user.email,
        session_id=session_id,
        session_version=user.session_version,
    )


def _is_localhost_request(request: Request) -> bool:
    """Return True only when the request targets localhost."""
    hostname = (request.url.hostname or "").lower()
    return hostname in {"localhost", "127.0.0.1", "::1"}


def _set_session_cookie(
    request: Request,
    response: Response,
    *,
    numeric_user_id: int,
    session_version: int,
) -> None:
    session_id = f"sess-{secrets.token_hex(8)}"
    signed = create_session_token(
        user_id=_format_user_id(numeric_user_id),
        numeric_user_id=numeric_user_id,
        session_id=session_id,
        session_version=session_version,
    )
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


@router.post(
    "/register",
    response_model=AuthUserResponse,
    dependencies=[Depends(require_csrf_protection)],
)
async def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
) -> AuthUserResponse:
    """Register a new user with an Argon2id-hashed password and set a session cookie."""
    client_ip = get_client_ip(request)
    rate_limiter.check(
        f"register_ip:{client_ip}",
        limit=settings.register_ip_rate_limit,
        window_seconds=settings.register_ip_rate_window_seconds,
    )

    email = _normalize_email(body.email)
    ph = _get_password_hasher()
    password_hash = ph.hash(body.password)

    try:
        user = await get_user_repository().create_user(
            email=email,
            password_hash=password_hash,
        )
    except DuplicateEmailError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to complete registration.",
        ) from exc

    _set_session_cookie(
        request,
        response,
        numeric_user_id=user.id,
        session_version=user.session_version,
    )
    return AuthUserResponse(user_id=_format_user_id(user.id), email=user.email)


@router.post(
    "/login",
    response_model=AuthUserResponse,
    dependencies=[Depends(require_csrf_protection)],
)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
) -> AuthUserResponse:
    """Authenticate with email + password, rotate the session cookie, and rehash if needed."""
    client_ip = get_client_ip(request)
    email = _normalize_email(body.email)

    rate_limiter.check(
        f"login_ip:{client_ip}",
        limit=settings.login_ip_rate_limit,
        window_seconds=settings.login_ip_rate_window_seconds,
    )
    rate_limiter.check(
        f"login_email:{email}",
        limit=settings.login_email_rate_limit,
        window_seconds=settings.login_email_rate_window_seconds,
    )

    repo = get_user_repository()
    user = await repo.get_by_email(email)
    ph = _get_password_hasher()

    if user is None:
        try:
            ph.verify(_DUMMY_PASSWORD_HASH, body.password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            pass
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    try:
        ph.verify(user.password_hash, body.password)
    except (VerifyMismatchError, VerificationError, InvalidHashError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        ) from exc

    if ph.check_needs_rehash(user.password_hash):
        await repo.update_password_hash(user.id, ph.hash(body.password))

    _set_session_cookie(
        request,
        response,
        numeric_user_id=user.id,
        session_version=user.session_version,
    )
    return AuthUserResponse(user_id=_format_user_id(user.id), email=user.email)


@router.post(
    "/logout",
    dependencies=[Depends(require_csrf_protection)],
)
async def logout(request: Request, response: Response) -> dict[str, str]:
    """Invalidate the current session_version in the DB and clear the session cookie."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        try:
            _, numeric_user_id, _, session_version = _decode_session_claims(token)
            repo = get_user_repository()
            user = await repo.get_by_id(numeric_user_id)
            if user is not None and user.session_version == session_version:
                await repo.bump_session_version(user.id)
        except HTTPException:
            pass

    secure_cookie = request.url.scheme == "https" or not _is_localhost_request(request)
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=secure_cookie,
    )
    return {"status": "ok"}


class DeleteAccountRequest(BaseModel):
    """Payload to permanently delete the authenticated user's data."""

    password: str = Field(min_length=1, max_length=128)


@router.get("/me", response_model=AuthUserResponse)
async def get_me(
    request: Request,
) -> AuthUserResponse:
    """Return the currently authenticated user or 401."""
    user = await get_current_user(request)
    return AuthUserResponse(user_id=user.user_id, email=user.email)


@router.delete(
    "/me",
    dependencies=[Depends(require_csrf_protection)],
)
async def delete_my_data(
    body: DeleteAccountRequest,
    request: Request,
    response: Response,
) -> dict[str, str]:
    """Verify current password, delete all user rows and Redis keys, and clear cookie."""
    current = await get_current_user(request)
    repo = get_user_repository()
    user = await repo.get_by_id(current.numeric_user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    ph = _get_password_hasher()
    try:
        ph.verify(user.password_hash, body.password)
    except (VerifyMismatchError, VerificationError, InvalidHashError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid password",
        ) from exc

    await get_address_repository().delete_by_user(user.id)
    await get_provider_connection_repository().delete_by_user(user.id)
    await get_order_repository().delete_by_user(user.id)
    await get_preference_repository().delete_by_user(user.id)
    await get_favorite_repository().delete_all_by_user(user.id)
    await repo.delete_user_data(user.id)
    clear_user_redis_keys(current.user_id, user.email)
    from app.services.header_insight import invalidate_header_insight_cache

    invalidate_header_insight_cache(user.id)

    secure_cookie = request.url.scheme == "https" or not _is_localhost_request(request)
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=secure_cookie,
    )
    return {"status": "deleted"}
