"""Alert ingestion and deduplication tests."""

from __future__ import annotations

from src.config import AgentSettings
from src.ingest import DedupeCache, incident_from_alert
from src.models import Severity


def test_incident_from_alert(settings: AgentSettings) -> None:
    alert = {
        "labels": {
            "alertname": "KubePodOOMKilled",
            "severity": "critical",
            "namespace": "demo-app",
            "pod": "demo-api-123",
            "kind": "Pod",
        },
        "annotations": {"summary": "Container was OOM killed"},
        "fingerprint": "abc",
    }
    incident = incident_from_alert(alert, settings)
    assert incident.id.startswith("INC-")
    assert incident.severity == Severity.CRITICAL
    assert incident.incident_type == "oom_killed"
    assert incident.resource_name == "demo-api-123"
    assert incident.summary == "Container was OOM killed"
    assert incident.fingerprint == "abc"


def test_unknown_alert_defaults(settings: AgentSettings) -> None:
    incident = incident_from_alert({"labels": {"alertname": "SomethingNew"}}, settings)
    assert incident.severity == Severity.MEDIUM
    assert incident.namespace == settings.namespace
    assert incident.resource_name == "unknown"


def test_dedupe_cache_ttl() -> None:
    cache = DedupeCache(ttl_seconds=300)
    assert cache.first_seen("a") is True
    assert cache.first_seen("a") is False
    assert cache.first_seen("b") is True


def test_dedupe_disabled_when_ttl_zero() -> None:
    cache = DedupeCache(ttl_seconds=0)
    assert cache.first_seen("a") is True
    assert cache.first_seen("a") is True
