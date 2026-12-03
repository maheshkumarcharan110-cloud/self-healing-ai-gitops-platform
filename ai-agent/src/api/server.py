"""Alertmanager webhook API and incident status endpoints."""

from __future__ import annotations

import hmac
import logging
from typing import Any

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

from src.config import AgentSettings, get_settings
from src.ingest import DedupeCache, incident_from_alert
from src.logging_config import configure_logging
from src.models import Incident
from src.workflow import IncidentWorkflow

logger = logging.getLogger("agent.api")


class AlertmanagerAlert(BaseModel):
    status: str = "firing"
    labels: dict[str, str] = Field(default_factory=dict)
    annotations: dict[str, str] = Field(default_factory=dict)
    startsAt: str | None = None
    endsAt: str | None = None
    generatorURL: str | None = None
    fingerprint: str | None = None


class AlertmanagerPayload(BaseModel):
    version: str = "4"
    groupKey: str | None = None
    status: str = "firing"
    receiver: str | None = None
    groupLabels: dict[str, str] = Field(default_factory=dict)
    commonLabels: dict[str, str] = Field(default_factory=dict)
    commonAnnotations: dict[str, str] = Field(default_factory=dict)
    externalURL: str | None = None
    alerts: list[AlertmanagerAlert] = Field(default_factory=list)

    model_config = {"extra": "ignore"}


def create_app(
    settings: AgentSettings | None = None, workflow: IncidentWorkflow | None = None
) -> FastAPI:
    app_settings = settings or get_settings()
    configure_logging(app_settings.log_level)
    flow = workflow or IncidentWorkflow(app_settings)
    dedupe = DedupeCache(app_settings.dedupe_ttl_seconds)

    app = FastAPI(
        title="Self-Healing AI Incident Agent",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.workflow = flow
    app.state.dedupe = dedupe
    app.state.settings = app_settings

    def _authorise(authorization: str | None) -> None:
        if not app_settings.webhook_auth_required:
            return
        if not app_settings.alert_webhook_token:
            raise HTTPException(status_code=503, detail="Webhook token is not configured")
        expected = f"Bearer {app_settings.alert_webhook_token}"
        if not authorization or not hmac.compare_digest(authorization, expected):
            raise HTTPException(status_code=401, detail="Invalid webhook credentials")

    def _safe_process(incident: Incident) -> None:
        try:
            flow.process(incident)
        except Exception:  # noqa: BLE001 - background task must not crash the server
            logger.exception(
                "background incident processing failed", extra={"incident_id": incident.id}
            )

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", include_in_schema=False)
    async def readyz() -> dict[str, str]:
        return {"status": "ready"}

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.post("/webhook/alertmanager", status_code=202)
    async def alertmanager_webhook(
        payload: AlertmanagerPayload,
        background: BackgroundTasks,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _authorise(authorization)
        accepted: list[str] = []
        skipped: list[str] = []
        for alert in payload.alerts:
            if alert.status != "firing":
                skipped.append("resolved")
                continue
            key = alert.fingerprint or f"{alert.labels.get('alertname')}:{alert.labels.get('pod')}"
            if not dedupe.first_seen(key):
                skipped.append("duplicate")
                continue
            incident = incident_from_alert(alert.model_dump(), app_settings)
            background.add_task(_safe_process, incident)
            accepted.append(incident.id)
        return {"accepted": accepted, "skipped": skipped}

    @app.get("/api/incidents")
    async def list_incidents(limit: int = 50) -> dict[str, Any]:
        reports = flow.recent(limit=max(1, min(limit, 100)))
        return {
            "count": len(reports),
            "incidents": [
                {
                    "id": report.incident.id,
                    "type": report.diagnosis.incident_type,
                    "severity": report.diagnosis.severity.value,
                    "status": report.incident.status.value,
                    "resource": report.incident.resource_name,
                    "diagnosis_source": report.diagnosis.source,
                    "confidence": report.diagnosis.confidence,
                    "pull_request_url": report.pull_request_url,
                    "generated_at": report.generated_at.isoformat(),
                }
                for report in reports
            ],
        }

    @app.get("/api/incidents/{incident_id}")
    async def get_incident(incident_id: str) -> dict[str, Any]:
        report = flow.get(incident_id)
        if report is None:
            raise HTTPException(status_code=404, detail="Incident not found")
        return report.model_dump(mode="json")

    return app


app = create_app()
