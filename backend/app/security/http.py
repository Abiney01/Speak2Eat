"""HTTP security helpers: client IP extraction and CSRF protection."""

from urllib.parse import urlparse

from fastapi import HTTPException, Request, status

from app.settings import settings

CSRF_HEADER_NAME = "X-Requested-With"


def get_client_ip(request: Request) -> str:
    """Extract client IP from direct peer, or X-Forwarded-For only if TRUSTED_PROXY is True."""
    if settings.trusted_proxy:
        xff = request.headers.get("x-forwarded-for", "").strip()
        if xff:
            first_ip = xff.split(",")[0].strip()
            if first_ip:
                return first_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _extract_origin(url_value: str) -> str:
    """Return scheme://netloc for a URL or Origin header value."""
    parsed = urlparse(url_value.strip())
    if not parsed.scheme or not parsed.netloc:
        return ""
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def require_csrf_protection(request: Request) -> None:
    """Enforce JSON content-type, custom header, and Origin/Referer allowlist on state-changing requests."""
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return

    content_type = request.headers.get("content-type", "")
    media_type = content_type.split(";", 1)[0].strip().lower()
    if media_type != "application/json":
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Content-Type must be application/json",
        )

    if not request.headers.get(CSRF_HEADER_NAME, "").strip():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing required CSRF header",
        )

    allowed_origins = {origin.lower() for origin in settings.cors_origins}
    origin = request.headers.get("origin", "").strip()
    if origin:
        if _extract_origin(origin) not in allowed_origins:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Origin not allowed",
            )
        return

    referer = request.headers.get("referer", "").strip()
    if referer and _extract_origin(referer) not in allowed_origins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Referer not allowed",
        )
