"""Webhook API tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src.api.server import create_app
from src.config import AgentSettings
from src.diagnosis.rules import diagnose_with_rules
from src.models import IncidentReport, IncidentStatus, RemediationProposal

from .conftest import build_settings, make_evidence, make_incident


class FakeWorkflow:
    def __init__(self) -> None:
        self.processed: list = []
        self.reports: list[IncidentReport] = []

    def process(self, incident):
        self.processed.append(incident)
        return None

    def recent(self, limit: int = 50):
        return self.reports[-limit:][::-1]

    def get(self, incident_id: str):
        return next((r for r in self.reports if r.incident.id == incident_id), None)


def _report() -> IncidentReport:
    incident = make_incident()
    evidence = make_evidence()
    diagnosis = diagnose_with_rules(incident, evidence)
    proposal = RemediationProposal(
        summary="manual",
        changes=[],
        risk="risk",
        rollback="none",
        manual_review_required=True,
    )
    incident.status = IncidentStatus.BLOCKED
    return IncidentReport(
        incident=incident, evidence=evidence, diagnosis=diagnosis, proposal=proposal
    )


def _payload(fingerprint: str = "fp-1", status: str = "firing") -> dict:
    return {
        "version": "4",
        "status": status,
        "alerts": [
            {
                "status": status,
                "labels": {
                    "alertname": "KubePodCrashLooping",
                    "severity": "critical",
                    "namespace": "demo-app",
                    "pod": "demo-api-abc",
                },
                "annotations": {"summary": "Pod is crash looping"},
                "fingerprint": fingerprint,
            }
        ],
    }


def _client(settings: AgentSettings, workflow: FakeWorkflow | None = None) -> TestClient:
    flow = workflow or FakeWorkflow()
    return TestClient(create_app(settings, workflow=flow))  # type: ignore[arg-type]


def test_health_and_metrics(settings: AgentSettings) -> None:
    client = _client(settings)
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").json() == {"status": "ready"}
    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "ai_agent_incidents_total" in metrics.text


def test_webhook_accepts_firing_alert(settings: AgentSettings) -> None:
    workflow = FakeWorkflow()
    client = _client(settings, workflow)
    response = client.post("/webhook/alertmanager", json=_payload())
    assert response.status_code == 202
    assert len(response.json()["accepted"]) == 1
    assert len(workflow.processed) == 1
    assert workflow.processed[0].namespace == "demo-app"


def test_webhook_deduplicates(settings: AgentSettings) -> None:
    workflow = FakeWorkflow()
    client = _client(settings, workflow)
    client.post("/webhook/alertmanager", json=_payload("same"))
    second = client.post("/webhook/alertmanager", json=_payload("same"))
    assert second.json()["skipped"] == ["duplicate"]
    assert len(workflow.processed) == 1


def test_resolved_alerts_are_skipped(settings: AgentSettings) -> None:
    workflow = FakeWorkflow()
    client = _client(settings, workflow)
    response = client.post("/webhook/alertmanager", json=_payload(status="resolved"))
    assert response.json()["skipped"] == ["resolved"]
    assert not workflow.processed


def test_token_is_enforced(tmp_path) -> None:
    settings = build_settings(
        tmp_path, webhook_auth_required=True, alert_webhook_token="s3cret-token"
    )
    client = _client(settings)
    assert client.post("/webhook/alertmanager", json=_payload()).status_code == 401
    ok = client.post(
        "/webhook/alertmanager",
        json=_payload("fp-auth"),
        headers={"Authorization": "Bearer s3cret-token"},
    )
    assert ok.status_code == 202


def test_incident_listing_and_lookup(settings: AgentSettings) -> None:
    workflow = FakeWorkflow()
    workflow.reports.append(_report())
    client = _client(settings, workflow)
    listing = client.get("/api/incidents").json()
    assert listing["count"] == 1
    assert listing["incidents"][0]["id"] == "INC-TEST-0001"
    detail = client.get("/api/incidents/INC-TEST-0001")
    assert detail.status_code == 200
    assert detail.json()["diagnosis"]["incident_type"] == "crash_loop"
    assert client.get("/api/incidents/nope").status_code == 404
