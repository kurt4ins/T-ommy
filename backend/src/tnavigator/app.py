"""Composition root: builds the Litestar application out of the modules."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import msgspec
from litestar import Litestar, MediaType, Request, Response, get
from litestar.config.cors import CORSConfig
from litestar.di import Provide
from litestar.openapi import OpenAPIConfig
from litestar.openapi.plugins import ScalarRenderPlugin, SwaggerRenderPlugin
from litestar.status_codes import (
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_403_FORBIDDEN,
    HTTP_404_NOT_FOUND,
    HTTP_409_CONFLICT,
    HTTP_422_UNPROCESSABLE_ENTITY,
    HTTP_503_SERVICE_UNAVAILABLE,
)
from sqlalchemy import text

from tnavigator import analytics, errors
from tnavigator.broker import broker
from tnavigator.config import get_settings
from tnavigator.db import get_engine, get_sessionmaker
from tnavigator.modules.accompaniment.infrastructure.http import AccompanimentController
from tnavigator.modules.accounts.infrastructure.auth import jwt_auth
from tnavigator.modules.accounts.infrastructure.http import AccountsController
from tnavigator.modules.agent.infrastructure.http import AgentController
from tnavigator.modules.catalog.infrastructure.http import CatalogController, CatalogStaffController
from tnavigator.modules.planning.infrastructure.http import PlanningController
from tnavigator.modules.profile.infrastructure.http import ProfileController
from tnavigator.web import DB_SESSION_KEY, provide_db_session

_STATUS_BY_ERROR: dict[type[errors.AppError], int] = {
    errors.InvalidInputError: HTTP_422_UNPROCESSABLE_ENTITY,
    errors.NotAuthenticatedError: HTTP_401_UNAUTHORIZED,
    errors.NotAllowedError: HTTP_403_FORBIDDEN,
    errors.NotFoundError: HTTP_404_NOT_FOUND,
    errors.ConflictError: HTTP_409_CONFLICT,
}


class ErrorResponse(msgspec.Struct):
    """Body of every business error."""

    status_code: int
    code: str
    """Stable machine-readable reason, for example ``email_taken``."""
    detail: str
    """Text for the person, in Russian."""


class HealthResponse(msgspec.Struct):
    status: str


def _handle_app_error(_: Request, exc: errors.AppError) -> Response[ErrorResponse]:  # type: ignore[type-arg]
    status = next((s for kind, s in _STATUS_BY_ERROR.items() if isinstance(exc, kind)), HTTP_400_BAD_REQUEST)
    return Response(
        ErrorResponse(status_code=status, code=exc.code, detail=exc.detail),
        status_code=status,
        media_type=MediaType.JSON,
    )


@get("/api/health", tags=["system"], summary="Liveness and database check")
async def health() -> Response[HealthResponse]:
    try:
        async with get_sessionmaker()() as session:
            await session.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 - any failure means "not healthy"
        return Response(HealthResponse(status="database_unavailable"), status_code=HTTP_503_SERVICE_UNAVAILABLE)
    return Response(HealthResponse(status="ok"))


class AnalyticsConfigResponse(msgspec.Struct):
    """Product analytics for the frontend. Both empty when it is off: the frontend then sends nothing."""

    posthog_key: str | None
    posthog_host: str | None


@get("/api/analytics/config", tags=["system"], summary="Product analytics settings for the frontend")
async def analytics_config() -> AnalyticsConfigResponse:
    settings = get_settings()
    if not settings.posthog_api_key:
        return AnalyticsConfigResponse(posthog_key=None, posthog_host=None)
    # The project key is public by design: PostHog accepts events with it but gives nothing back.
    return AnalyticsConfigResponse(posthog_key=settings.posthog_api_key, posthog_host=settings.posthog_host)


@asynccontextmanager
async def _lifespan(_: Litestar) -> AsyncIterator[None]:
    # The API only sends tasks; the worker process starts the broker itself.
    if not broker.is_worker_process:
        await broker.startup()
    try:
        yield
    finally:
        if not broker.is_worker_process:
            await broker.shutdown()
        await get_engine().dispose()
        analytics.shutdown()


def create_app() -> Litestar:
    settings = get_settings()
    return Litestar(
        route_handlers=[
            health,
            analytics_config,
            AccountsController,
            ProfileController,
            CatalogController,
            CatalogStaffController,
            AccompanimentController,
            PlanningController,
            AgentController,
        ],
        dependencies={DB_SESSION_KEY: Provide(provide_db_session)},
        on_app_init=[jwt_auth.on_app_init],
        exception_handlers={errors.AppError: _handle_app_error},
        lifespan=[_lifespan],
        cors_config=CORSConfig(allow_origins=settings.cors_origins, allow_credentials=True),
        openapi_config=OpenAPIConfig(
            title="Т-Навигатор API",
            version="0.1.0",
            description="API сервиса Т-Навигатор. Схема доступна в /schema/openapi.json.",
            path="/schema",
            render_plugins=[ScalarRenderPlugin(), SwaggerRenderPlugin()],
        ),
        debug=settings.environment == "dev",
    )


app = create_app()
