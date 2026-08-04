"""
FastAPI dependency providers.

`get_db` re-exports Module 1's session dependency so routers have one
canonical import path (`app.api.deps`) rather than reaching into `app.db.session`
directly. `require_internal_api_key` implements the SECURITY requirement to
"validate API requests": every request from the Electron shell must present
the shared secret configured in `Settings.resolved_internal_api_secret`.
"""
from __future__ import annotations

from fastapi import Header, HTTPException, status

from app.core.config import get_settings
from app.db.session import get_db  # noqa: F401  (re-exported for router imports)


def require_internal_api_key(x_internal_api_key: str | None = Header(default=None)) -> None:
    settings = get_settings()
    if x_internal_api_key != settings.resolved_internal_api_secret:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid X-Internal-Api-Key header.",
        )
