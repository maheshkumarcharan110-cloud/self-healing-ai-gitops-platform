"""Deterministic, reviewable remediation templates for the demo Helm values."""

from __future__ import annotations

import io
import math
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from src.config import AgentSettings
from src.models import Diagnosis, FileChange, Incident, RemediationProposal

MEMORY_SUFFIXES = {
    "Ki": 1024,
    "Mi": 1024**2,
    "Gi": 1024**3,
    "Ti": 1024**4,
    "K": 1000,
    "M": 1000**2,
    "G": 1000**3,
}
MAX_MEMORY_BYTES = 2 * 1024**3


class TemplateError(RuntimeError):
    pass


def parse_memory(value: str) -> int:
    for suffix, multiplier in MEMORY_SUFFIXES.items():
        if value.endswith(suffix):
            return int(float(value[: -len(suffix)]) * multiplier)
    return int(value)


def format_memory(value: int) -> str:
    for suffix, divisor in (("Gi", 1024**3), ("Mi", 1024**2), ("Ki", 1024)):
        if value >= divisor and value % divisor == 0:
            return f"{value // divisor}{suffix}"
    return f"{math.ceil(value / 1024**2)}Mi"


def _bump_memory(values: dict[str, Any], incident: Incident) -> str:
    resources = values.setdefault("resources", {})
    limits = resources.setdefault("limits", {})
    requests = resources.setdefault("requests", {})
    current_raw = str(limits.get("memory", "256Mi"))
    try:
        current = parse_memory(current_raw)
    except ValueError as exc:
        raise TemplateError(f"Unparseable memory limit {current_raw!r}") from exc
    if current >= MAX_MEMORY_BYTES:
        raise TemplateError("memory limit is already at the 2Gi safety ceiling")
    proposed = min(int(current * 1.5), MAX_MEMORY_BYTES)
    if proposed <= current:
        proposed = min(current + 128 * 1024**2, MAX_MEMORY_BYTES)
    limits["memory"] = format_memory(proposed)

    try:
        request_bytes = parse_memory(str(requests.get("memory", "64Mi")))
    except ValueError:
        request_bytes = 64 * 1024**2
    requests["memory"] = format_memory(min(request_bytes, proposed))
    return f"memory limit {current_raw} -> {limits['memory']} for {incident.resource_name}"


def _demo_fault_active(values: dict[str, Any]) -> bool:
    env = values.get("env", {}) or {}
    demo = str(env.get("APP_DEMO_MODE", "false")).lower() == "true"
    fault = str(env.get("APP_FAULT_MODE", "none")).lower() not in {"none", ""}
    return demo or fault


def _set_demo_safe_env(values: dict[str, Any]) -> str:
    env = values.setdefault("env", {})
    env["APP_DEMO_MODE"] = "false"
    env["APP_FAULT_MODE"] = "none"
    return "disabled demo fault injection (APP_DEMO_MODE=false, APP_FAULT_MODE=none)"


def _relax_probe(values: dict[str, Any], probe_name: str) -> str:
    probes = values.setdefault("probes", {})
    probe = probes.setdefault(probe_name, {})
    old_delay = int(probe.get("initialDelaySeconds", 5))
    old_threshold = int(probe.get("failureThreshold", 3))
    probe["initialDelaySeconds"] = min(old_delay + 5, 120)
    probe["failureThreshold"] = max(old_threshold, 5)
    probe.setdefault("periodSeconds", 10)
    probe.setdefault("timeoutSeconds", 3)
    return (
        f"{probe_name} probe initialDelaySeconds {old_delay} -> {probe['initialDelaySeconds']}, "
        f"failureThreshold {old_threshold} -> {probe['failureThreshold']}"
    )


def _harden_security_context(values: dict[str, Any]) -> str:
    values["podSecurityContext"] = {
        "runAsNonRoot": True,
        "runAsUser": 10001,
        "runAsGroup": 10001,
        "fsGroup": 10001,
        "seccompProfile": {"type": "RuntimeDefault"},
    }
    values["securityContext"] = {
        "allowPrivilegeEscalation": False,
        "privileged": False,
        "readOnlyRootFilesystem": True,
        "runAsNonRoot": True,
        "runAsUser": 10001,
        "capabilities": {"drop": ["ALL"]},
        "seccompProfile": {"type": "RuntimeDefault"},
    }
    resources = values.setdefault("resources", {})
    requests = resources.setdefault("requests", {})
    limits = resources.setdefault("limits", {})
    requests.setdefault("cpu", "100m")
    requests.setdefault("memory", "128Mi")
    limits.setdefault("cpu", "500m")
    limits.setdefault("memory", "256Mi")
    return (
        "set non-root security context, read-only root filesystem, "
        "dropped capabilities, and resource bounds"
    )


def _round_trip_yaml() -> YAML:
    yaml = YAML(typ="rt")
    yaml.preserve_quotes = True
    yaml.indent(mapping=2, sequence=4, offset=2)
    yaml.width = 120
    return yaml


def build_template(
    incident: Incident,
    diagnosis: Diagnosis,
    values_text: str,
    settings: AgentSettings,
) -> RemediationProposal:
    yaml = _round_trip_yaml()
    try:
        values = yaml.load(values_text)
    except YAMLError as exc:
        raise TemplateError(
            f"current values file is not valid YAML: {exc.__class__.__name__}"
        ) from exc
    if not isinstance(values, dict):
        raise TemplateError("current values file is not a YAML mapping")

    reason = ""
    if diagnosis.incident_type in {"oom_killed", "high_memory"}:
        reason = _bump_memory(values, incident)
    elif diagnosis.incident_type == "crash_loop":
        if _demo_fault_active(values):
            reason = _set_demo_safe_env(values)
        else:
            reason = _relax_probe(values, "startup")
    elif diagnosis.incident_type == "readiness_failure":
        reason = _relax_probe(values, "readiness")
    elif diagnosis.incident_type == "liveness_failure":
        reason = _relax_probe(values, "liveness")
    elif diagnosis.incident_type == "deployment_failure":
        reason = _relax_probe(values, "startup")
    elif diagnosis.incident_type == "security_policy_violation":
        reason = _harden_security_context(values)
    else:
        raise TemplateError(f"no deterministic template for {diagnosis.incident_type}")

    buffer = io.StringIO()
    yaml.dump(values, buffer)
    rendered = buffer.getvalue()
    change = FileChange(
        path=settings.values_file,
        content=rendered,
        rationale=f"{reason}. Diagnosis: {diagnosis.summary}",
    )
    return RemediationProposal(
        summary=f"Adjust GitOps values to remediate {diagnosis.incident_type}",
        changes=[change],
        risk="Rolling update; all replicas use the new configuration after ArgoCD sync.",
        rollback=(
            "Revert this pull request (or `argocd app rollback`) to restore the previous "
            "Git revision; ArgoCD will reconcile the prior configuration."
        ),
        validation_steps=list(diagnosis.validation_steps)
        + [
            "Confirm ArgoCD reports Synced/Healthy",
            "Verify the public health endpoint and metrics",
        ],
    )
