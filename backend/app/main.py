"""FastAPI application entrypoint."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth import _get_signing_secret
from app.api.auth import router as auth_router
from app.api.livekit import router as livekit_router
from app.settings import MIN_SESSION_SECRET_LENGTH, settings


def validate_startup_settings() -> None:
    """Validate critical security settings at startup."""
    if settings.app_env.strip().lower() != "dev":
        if len(settings.session_secret.strip()) < MIN_SESSION_SECRET_LENGTH:
            raise RuntimeError(
                f"SESSION_SECRET must be at least {MIN_SESSION_SECRET_LENGTH} "
                "characters when APP_ENV is not 'dev'."
            )
    else:
        _get_signing_secret()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Run startup security checks before serving requests."""
    validate_startup_settings()
    yield


app = FastAPI(title="Speak2Eat API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

app.include_router(auth_router)
app.include_router(livekit_router)


@app.get("/health")
def health() -> dict[str, str]:
    """Return service health status."""
    return {"status": "ok"}
