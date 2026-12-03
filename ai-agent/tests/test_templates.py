"""Deterministic remediation template tests."""

from __future__ import annotations

import pytest
import yaml

from src.config import AgentSettings
from src.diagnosis.rules import diagnose_with_rules
from src.models import Diagnosis, Severity
from src.remediation.templates import TemplateError, build_template, format_memory, parse_memory

from .conftest import VALUES_YAML, make_evidence, make_incident


def _diagnosis(text: str) -> Diagnosis:
    return diagnose_with_rules(make_incident(), make_evidence(text))


def test_parse_and_format_memory() -> None:
    assert parse_memory("256Mi") == 256 * 1024**2
    assert parse_memory("1Gi") == 1024**3
    assert format_memory(384 * 1024**2) == "384Mi"


def test_oom_increases_memory_limit(settings: AgentSettings) -> None:
    incident = make_incident()
    proposal = build_template(
        incident, _diagnosis("OOMKilled exit code 137"), VALUES_YAML, settings
    )
    values = yaml.safe_load(proposal.changes[0].content)
    assert parse_memory(values["resources"]["limits"]["memory"]) > 256 * 1024**2
    assert parse_memory(values["resources"]["requests"]["memory"]) <= parse_memory(
        values["resources"]["limits"]["memory"]
    )
    assert "memory limit" in proposal.changes[0].rationale
    assert proposal.rollback


def test_oom_at_ceiling_fails_safely(settings: AgentSettings) -> None:
    values = yaml.safe_load(VALUES_YAML)
    values["resources"]["limits"]["memory"] = "2Gi"
    with pytest.raises(TemplateError, match="ceiling"):
        build_template(
            make_incident(),
            _diagnosis("OOMKilled"),
            yaml.safe_dump(values),
            settings,
        )


def test_readiness_probe_is_relaxed(settings: AgentSettings) -> None:
    proposal = build_template(
        make_incident(),
        _diagnosis("Readiness probe failed"),
        VALUES_YAML,
        settings,
    )
    values = yaml.safe_load(proposal.changes[0].content)
    assert values["probes"]["readiness"]["failureThreshold"] >= 5
    assert values["probes"]["readiness"]["initialDelaySeconds"] >= 10


def test_crash_loop_disables_demo_fault(settings: AgentSettings) -> None:
    proposal = build_template(
        make_incident(),
        _diagnosis("CrashLoopBackOff"),
        VALUES_YAML,
        settings,
    )
    values = yaml.safe_load(proposal.changes[0].content)
    assert values["env"]["APP_DEMO_MODE"] == "false"
    assert values["env"]["APP_FAULT_MODE"] == "none"


def test_security_violation_hardens_context(settings: AgentSettings) -> None:
    insecure = "resources:\n  limits:\n    memory: 128Mi\n"
    proposal = build_template(
        make_incident(),
        _diagnosis("Kyverno policy violation: privileged"),
        insecure,
        settings,
    )
    values = yaml.safe_load(proposal.changes[0].content)
    assert values["securityContext"]["allowPrivilegeEscalation"] is False
    assert values["securityContext"]["capabilities"]["drop"] == ["ALL"]
    assert values["securityContext"]["readOnlyRootFilesystem"] is True
    assert values["resources"]["limits"]["cpu"]


def test_template_preserves_comments_and_formatting(settings: AgentSettings) -> None:
    commented = VALUES_YAML.replace(
        "resources:", "# operator note: keep requests below limits\nresources:", 1
    )
    proposal = build_template(make_incident(), _diagnosis("OOMKilled"), commented, settings)
    content = proposal.changes[0].content
    assert "# operator note: keep requests below limits" in content
    assert "  # operator note" not in content


def test_unsupported_type_raises(settings: AgentSettings) -> None:
    diagnosis = Diagnosis(
        incident_type="image_pull",
        severity=Severity.HIGH,
        summary="x",
        likely_root_cause="x",
        confidence=0.5,
        remediation_summary="x",
    )
    with pytest.raises(TemplateError):
        build_template(make_incident(), diagnosis, VALUES_YAML, settings)


def test_invalid_values_yaml_raises(settings: AgentSettings) -> None:
    with pytest.raises(TemplateError, match="not valid YAML"):
        build_template(make_incident(), _diagnosis("OOMKilled"), "a: [", settings)
