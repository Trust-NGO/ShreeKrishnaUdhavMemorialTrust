"""Application middleware setup."""

import logging
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from core.config import SESSION_SECRET_KEY, ENVIRONMENT

logger = logging.getLogger(__name__)


def setup_middlewares(app: FastAPI) -> None:
    """Register secure, bounded admin session cookies."""
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=[
            "shrikrishnaudhavmemorialtrust.org",
            "www.shrikrishnaudhavmemorialtrust.org",
            "shree-krishna-udhav-memorial-trust.onrender.com",
            "*.onrender.com",
            "localhost",
            "127.0.0.1",
        ],
    )
    app.add_middleware(
        SessionMiddleware,
        secret_key=SESSION_SECRET_KEY,
        max_age=8 * 60 * 60,
        same_site="lax",
        https_only=(ENVIRONMENT == "production"),
    )


async def error_handling_middleware(request: Request, call_next):
    """Apply same-origin checks to admin state-changing requests."""
    try:
        protected_write = (
            request.url.path.startswith("/admin/")
            or request.url.path.startswith("/api/events")
        )
        if protected_write and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            source = request.headers.get("origin") or request.headers.get("referer")
            if not source or urlsplit(source).netloc != request.url.netloc:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Cross-origin request blocked"},
                )
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if ENVIRONMENT == "production":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.url.path.startswith("/admin/"):
            response.headers["Cache-Control"] = "no-store"
        return response
    except Exception as exc:
        logger.error("Unhandled error: %s", str(exc), exc_info=True)
        detail = str(exc) if ENVIRONMENT != "production" else None
        return JSONResponse(
            status_code=500,
            content={"error": "Internal server error", "detail": detail},
        )
