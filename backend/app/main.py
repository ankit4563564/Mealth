"""Mealth API entry point.

Run with ``uvicorn app.main:create_app --factory`` (see the repository README).
The factory form means importing this module never requires a configured environment.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import health
from app.api.v1.router import api_router
from app.core.config import Environment, Settings, get_settings
from app.core.database import create_engine, create_session_factory
from app.core.errors import ErrorResponse, register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import REQUEST_ID_HEADER, RequestContextMiddleware
from app.core.state import AppResources
from app.core.storage import S3ObjectStorage
from app.integrations.otp import build_otp_sender

logger = logging.getLogger(__name__)

ResourceFactory = Callable[[Settings], AppResources]


def build_resources(settings: Settings) -> AppResources:
    engine = create_engine(settings)
    return AppResources(
        settings=settings,
        engine=engine,
        session_factory=create_session_factory(engine),
        storage=S3ObjectStorage.from_settings(settings),
        otp_sender=build_otp_sender(settings),
    )


def create_app(
    settings: Settings | None = None,
    resource_factory: ResourceFactory = build_resources,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_format)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        resources = resource_factory(settings)
        app.state.resources = resources
        logger.info(
            "application started",
            extra={"environment": settings.environment.value, "version": settings.app_version},
        )
        try:
            yield
        finally:
            await resources.engine.dispose()
            logger.info("application stopped")

    # Interactive API docs are only exposed outside production.
    docs_enabled = settings.environment is not Environment.PRODUCTION
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        debug=settings.debug,
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs_enabled else None,
        responses={
            422: {"model": ErrorResponse, "description": "Validation error"},
            500: {"model": ErrorResponse, "description": "Internal error"},
        },
    )

    if settings.cors_allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_allowed_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", REQUEST_ID_HEADER],
            expose_headers=[REQUEST_ID_HEADER],
        )
    # Added last so it is the outermost middleware and covers every response.
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)
    app.include_router(health.router)
    app.include_router(api_router)
    return app
