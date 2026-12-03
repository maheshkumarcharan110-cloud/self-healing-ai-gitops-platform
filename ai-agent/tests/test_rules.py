"""Rules-based diagnosis tests."""

from __future__ import annotations

import pytest

from src.diagnosis.rules import diagnose_with_rules
from src.models import Evidence, EvidenceItem, Severity

from .conftest import make_evidence, make_incident


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Container OOMKilled with exit code 137", "oom_killed"),
        ("Back-off restarting failed container: CrashLoopBackOff", "crash_loop"),
        ("Failed to pull image: ErrImagePull", "image_pull"),
        ("Readiness probe failed: HTTP 503", "readiness_failure"),
        ("Liveness probe failed: connection refused", "liveness_failure"),
        ("0/1 nodes available: insufficient memory, unschedulable", "scheduling_failure"),
        ("Kyverno policy violation: privileged container", "security_policy_violation"),
        ("error rate above threshold: 5xx responses", "http_5xx"),
        ("High memory usage on container", "high_memory"),
        ("High CPU usage on container", "high_cpu"),
        ("Deployment rollout is not progressing", "deployment_failure"),
    ],
)
def test_classification(text: str, expected: str) -> None:
    diagnosis = diagnose_with_rules(make_incident(), make_evidence(text))
    assert diagnosis.incident_type == expected


def test_unknown_evidence_is_low_confidence() -> None:
    diagnosis = diagnose_with_rules(
        make_incident(incident_type="unknown"), make_evidence("something unusual happened")
    )
    assert diagnosis.incident_type == "unknown"
    assert diagnosis.confidence <= 0.3
    assert diagnosis.source == "rules"


def test_hint_used_when_evidence_is_empty() -> None:
    evidence = Evidence()
    diagnosis = diagnose_with_rules(make_incident(incident_type="oom_killed"), evidence)
    assert diagnosis.incident_type == "oom_killed"


def test_severity_downgraded_for_unknown_critical() -> None:
    diagnosis = diagnose_with_rules(
        make_incident(incident_type="unknown", severity=Severity.CRITICAL),
        make_evidence("unclassified"),
    )
    assert diagnosis.severity == Severity.HIGH


def test_diagnosis_always_has_caveats_and_validation() -> None:
    diagnosis = diagnose_with_rules(make_incident(), make_evidence())
    assert diagnosis.caveats
    assert diagnosis.validation_steps
    assert 0.0 <= diagnosis.confidence <= 0.9


def test_redactions_are_reported() -> None:
    evidence = Evidence()
    evidence.add(EvidenceItem(source="logs", summary="redacted evidence", data="x"))
    evidence.redactions = 3
    diagnosis = diagnose_with_rules(make_incident(), evidence)
    assert any("redacted" in caveat for caveat in diagnosis.caveats)
