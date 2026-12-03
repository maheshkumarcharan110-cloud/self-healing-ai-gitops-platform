"""Shared agent test fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.config import AgentSettings
from src.models import Evidence, EvidenceItem, Incident, Severity

VALUES_YAML = """\
image:
  repository: ghcr.io/example/self-healing-demo-api
  tag: "sha-abc123"
replicaCount: 2
resources:
  requests:
    cpu: 100m
    memory: 128Mi
  limits:
    cpu: 500m
    memory: 256Mi
probes:
  startup:
    enabled: true
    periodSeconds: 2
    failureThreshold: 30
  readiness:
    initialDelaySeconds: 5
    periodSeconds: 10
    timeoutSeconds: 2
    failureThreshold: 3
  liveness:
    initialDelaySeconds: 10
    periodSeconds: 15
    timeoutSeconds: 2
    failureThreshold: 3
env:
  APP_ENVIRONMENT: production
  APP_DEMO_MODE: "true"
  APP_FAULT_MODE: startup_crash
podSecurityContext:
  runAsNonRoot: true
  seccompProfile:
    type: RuntimeDefault
securityContext:
  allowPrivilegeEscalation: false
  privileged: false
  readOnlyRootFilesystem: true
  runAsNonRoot: true
  capabilities:
    drop: ["ALL"]
"""


def build_settings(tmp_path: Path, **overrides: object) -> AgentSettings:
    base: dict[str, object] = {
        "environment": "test",
        "log_level": "WARNING",
        "dry_run": True,
        "prometheus_enabled": False,
        "kubernetes_in_cluster": True,
        "github_repository": "example/self-healing-ai-gitops-platform",
        "github_token": None,
        "audit_log_path": str(tmp_path / "audit" / "incidents.jsonl"),
        "report_dir": str(tmp_path / "incidents"),
        "git_repo_path": str(tmp_path),
        "values_file": "gitops/environments/production/app-values.yaml",
        "allowed_paths": "helm/,gitops/environments/",
        "llm_provider": "none",
    }
    base.update(overrides)
    return AgentSettings(**base)


@pytest.fixture
def settings(tmp_path: Path) -> AgentSettings:
    return build_settings(tmp_path)


def make_incident(incident_type: str = "crash_loop", **overrides: object) -> Incident:
    data: dict[str, object] = {
        "id": "INC-TEST-0001",
        "alert_name": "KubePodCrashLooping",
        "incident_type": incident_type,
        "severity": Severity.HIGH,
        "namespace": "demo-app",
        "resource_kind": "Pod",
        "resource_name": "demo-api-abc123",
        "summary": "Pod is crash looping",
    }
    data.update(overrides)
    return Incident(**data)


def make_evidence(text: str = "CrashLoopBackOff: back-off restarting failed container") -> Evidence:
    evidence = Evidence()
    evidence.add(EvidenceItem(source="events", summary="1 Kubernetes event", data=text))
    return evidence


@pytest.fixture
def incident() -> Incident:
    return make_incident()


@pytest.fixture
def evidence() -> Evidence:
    return make_evidence()
