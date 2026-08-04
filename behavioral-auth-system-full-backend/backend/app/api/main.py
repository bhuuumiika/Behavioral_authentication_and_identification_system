"""
FastAPI application entrypoint.

Binds to 127.0.0.1 only (see `Settings.api_host`) — this service is never
meant to be reachable from the network, only from the Electron shell running
on the same machine. `create_app()` is a factory (not a bare module-level
`app = FastAPI()`) so tests can construct isolated app instances with
dependency overrides without import-time side effects.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.api.routers import auth, enrollment, evaluation, identification, models, users
from app.core.config import get_settings
from app.db.session import init_db

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db()
        if not settings.internal_api_shared_secret:
            logger.warning(
                "BBA_INTERNAL_API_SHARED_SECRET is not set — using a deterministic "
                "per-machine development secret. Set this explicitly before any "
                "production-like deployment."
            )
        yield

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=(
            "Behavioral Biometrics Continuous Authentication and User "
            "Identification System — local research prototype API."
        ),
        lifespan=lifespan,
    )

    @app.exception_handler(LookupError)
    def _handle_lookup_error(request: Request, exc: LookupError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})

    @app.exception_handler(ValueError)
    def _handle_value_error(request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(exc)})

    @app.get("/api/health", tags=["system"])
    def health_check() -> dict[str, str]:
        return {"status": "ok", "service": settings.app_name}

    app.include_router(users.router)
    app.include_router(enrollment.router)
    app.include_router(auth.router)
    app.include_router(identification.router)
    app.include_router(models.router)
    app.include_router(evaluation.router)

    return app 

app = create_app()

