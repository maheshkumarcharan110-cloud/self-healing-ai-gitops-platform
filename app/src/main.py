"""Application factory and exception handling."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.config import Settings, get_settings
from src.logging_config import configure_logging, request_id_var
from src.middleware import ObservabilityMiddleware
from src.monitoring.metrics import initialise_static_metrics
from src.routes.system import router as system_router
from src.services.faults import FaultInjector
from src.services.health import ApplicationInfo

logger = logging.getLogger("demo.app")


def _json_error(status_code: int, error: str, detail: object) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": error,
            "detail": detail,
            "request_id": request_id_var.get(),
        },
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or get_settings()
    configure_logging(app_settings.log_level)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "application starting",
            extra={
                "service": app_settings.name,
                "version": app_settings.version,
                "environment": app_settings.environment,
                "fault_mode": app_settings.fault_mode if app_settings.demo_mode else "disabled",
            },
        )
        application.state.faults.on_startup()
        yield
        logger.info("application stopped")

    app = FastAPI(
        title="Self-Healing Demo API",
        version=app_settings.version,
        description="Production-minded demo service for the Self-Healing AI GitOps Platform.",
        docs_url="/docs" if app_settings.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if app_settings.docs_enabled else None,
        lifespan=lifespan,
    )

    app.state.settings = app_settings
    app.state.info = ApplicationInfo(app_settings)
    app.state.faults = FaultInjector(app_settings)

    initialise_static_metrics(app_settings.version, app_settings.environment)
    app.add_middleware(ObservabilityMiddleware)
    app.include_router(system_router)

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if app_settings.environment != "production" else exc.detail
        return _json_error(exc.status_code, "http_error", detail)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _json_error(422, "validation_error", exc.errors())

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "unhandled exception",
            extra={"method": request.method, "path": request.url.path},
        )
        return _json_error(500, "internal_error", "Internal server error")

    return app


app = create_app()
