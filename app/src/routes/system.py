"""System, health, info, and metrics routes."""

from __future__ import annotations

from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from src.config import Settings
from src.monitoring.metrics import DEMO_FAULTS_ACTIVE, READINESS
from src.services.faults import FaultInjector
from src.services.health import ApplicationInfo, evaluate_readiness

router = APIRouter()


def get_app_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def get_info(request: Request) -> ApplicationInfo:
    return cast(ApplicationInfo, request.app.state.info)


def get_faults(request: Request) -> FaultInjector:
    return cast(FaultInjector, request.app.state.faults)


@router.get("/", tags=["system"], summary="Service landing page")
async def root(
    settings: Annotated[Settings, Depends(get_app_settings)],
    info: Annotated[ApplicationInfo, Depends(get_info)],
) -> dict[str, Any]:
    return {
        "service": settings.name,
        "version": settings.version,
        "status": "ok",
        "uptime_seconds": info.uptime_seconds,
        "endpoints": ["/health", "/ready", "/api/info", "/metrics"],
    }


@router.get("/health", tags=["health"], summary="Liveness probe")
async def health(faults: Annotated[FaultInjector, Depends(get_faults)]) -> Response:
    if not faults.liveness_ok():
        return Response(
            content='{"status":"unhealthy","reason":"liveness fault"}',
            media_type="application/json",
            status_code=503,
        )
    return Response(content='{"status":"healthy"}', media_type="application/json")


@router.get("/ready", tags=["health"], summary="Readiness probe")
async def ready(
    settings: Annotated[Settings, Depends(get_app_settings)],
    faults: Annotated[FaultInjector, Depends(get_faults)],
) -> Response:
    if not faults.readiness_ok():
        READINESS.set(0)
        return Response(
            content='{"status":"not_ready","checks":[{"name":"demo_fault","ok":false}]}',
            media_type="application/json",
            status_code=503,
        )
    report = await evaluate_readiness(settings, settings.dependency_check_url)
    READINESS.set(1 if report.ready else 0)
    import json

    return Response(
        content=json.dumps(report.as_dict()),
        media_type="application/json",
        status_code=200 if report.ready else 503,
    )


@router.get("/api/info", tags=["system"], summary="Application information")
async def api_info(
    settings: Annotated[Settings, Depends(get_app_settings)],
    info: Annotated[ApplicationInfo, Depends(get_info)],
    faults: Annotated[FaultInjector, Depends(get_faults)],
) -> dict[str, Any]:
    faults.record_application_request()
    if faults.should_fail_error_5xx():
        raise HTTPException(status_code=500, detail="Internal server error")
    payload = info.as_dict()
    payload.pop("hostname", None)  # avoid leaking infrastructure details publicly
    return payload


@router.get(
    "/metrics",
    tags=["observability"],
    summary="Prometheus metrics",
    include_in_schema=False,
)
async def metrics(
    settings: Annotated[Settings, Depends(get_app_settings)],
    faults: Annotated[FaultInjector, Depends(get_faults)],
) -> Response:
    if not settings.metrics_enabled:
        raise HTTPException(status_code=404, detail="Metrics disabled")
    if faults.active:
        DEMO_FAULTS_ACTIVE.labels(mode=faults.mode).set(1)
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
