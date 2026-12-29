"""Application middleware setup."""

import logging
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.sessions import SessionMiddleware

from core.config import SESSION_SECRET_KEY, ENVIRONMENT

logger = logging.getLogger(__name__)


def setup_middlewares(app: FastAPI) -> None:
    """Register secure, bounded admin session cookies."""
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
        if request.url.path.startswith("/admin/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            source = request.headers.get("origin") or request.headers.get("referer")
            if not source or urlsplit(source).netloc != request.url.netloc:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Cross-origin request blocked"},
                )
        return await call_next(request)
    except Exception as exc:
        logger.error("Unhandled error: %s", str(exc), exc_info=True)
        detail = str(exc) if ENVIRONMENT != "production" else None
        return JSONResponse(
            status_code=500,
            content={"error": "Internal server error", "detail": detail},
        )
