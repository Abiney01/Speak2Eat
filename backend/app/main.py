"""FastAPI application entrypoint."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth import _get_signing_secret
from app.api.auth import router as auth_router
from app.api.livekit import router as livekit_router
from app.api.me import router as me_router
from app.api.operators import router as operators_router
from app.api.orders import internal_router as internal_orders_router
from app.api.orders import router as orders_router
from app.api.preferences import internal_router as internal_preferences_router
from app.api.preferences import router as preferences_router
from app.db.session import disconnect_db
from app.logging_config import configure_logging
from app.settings import settings

configure_logging()


def validate_startup_settings() -> None:
    """Validate critical security settings at startup."""
    if settings.app_env.strip().lower() != "dev":
        try:
            settings._validate_non_dev_secrets()
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc
    else:
        _get_signing_secret()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Run startup security checks and clean up DB connections on shutdown."""
    validate_startup_settings()
    try:
        yield
    finally:
        await disconnect_db()


app = FastAPI(title="Speak2Eat API", lifespan=lifespan)


@app.middleware("http")
async def add_security_headers(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Attach baseline security headers to all API responses."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'none'; frame-ancestors 'none'",
    )
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Requested-With"],
)

app.include_router(auth_router)
app.include_router(livekit_router)
app.include_router(me_router)
app.include_router(operators_router)
app.include_router(orders_router)
app.include_router(internal_orders_router)
app.include_router(preferences_router)
app.include_router(internal_preferences_router)


@app.get("/health")
def health() -> dict[str, str]:
    """Return service health status."""
    return {"status": "ok"}
