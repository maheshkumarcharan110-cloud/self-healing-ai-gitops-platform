"""Deterministic rule-based diagnosis.

This is the always-available fallback.  It intentionally reports a *likely*
cause with a confidence score and caveats, never a confirmed root cause.
"""

from __future__ import annotations

import json

from src.models import Diagnosis, Evidence, Incident, Severity

RULES_VERSION = "1.0.0"

_TEMPLATES: dict[str, dict[str, object]] = {
    "oom_killed": {
        "summary": "Container memory usage exceeded its configured limit and was OOM-killed.",
        "root_cause": (
            "The kernel OOM killer terminated the container (typically exit code 137). "
            "The workload's memory limit is likely too low for its current load, or a "
            "memory leak/regression was introduced."
        ),
        "remediation": "Raise the container memory request/limit to a reviewed value and redeploy via GitOps.",
        "risks": [
            "Higher memory limit increases node pressure",
            "A leak may only delay the failure",
        ],
        "validation": [
            "Confirm the pod restarts without OOMKilled",
            "Watch container_memory_working_set_bytes for a sustained plateau",
            "Run the application smoke test",
        ],
        "confidence": 0.82,
    },
    "crash_loop": {
        "summary": "Container is repeatedly exiting during startup (CrashLoopBackOff).",
        "root_cause": (
            "The process fails before becoming healthy. Likely causes include an invalid "
            "configuration value, a missing dependency, or a deliberately injected startup fault."
        ),
        "remediation": "Correct the startup configuration in Git and let ArgoCD reconcile the fix.",
        "risks": [
            "A configuration change can affect all replicas",
            "The real fault may be external",
        ],
        "validation": [
            "New pods reach Ready with zero restarts",
            "Startup logs contain no traceback",
            "Deployment reports available replicas",
        ],
        "confidence": 0.78,
    },
    "image_pull": {
        "summary": "Kubernetes cannot pull the configured container image.",
        "root_cause": (
            "The image tag or digest does not exist, the registry is unavailable, or image "
            "pull credentials are missing/expired."
        ),
        "remediation": "Point the deployment at an existing, signed image digest published by CI.",
        "risks": ["Rolling back to an older image may reintroduce a previous bug"],
        "validation": [
            "Pod image pull succeeds",
            "Pod reaches Ready",
            "Deployment revision is observable in ArgoCD",
        ],
        "confidence": 0.85,
    },
    "readiness_failure": {
        "summary": "Pods are running but fail their readiness probe.",
        "root_cause": (
            "The readiness endpoint returns a failure or the probe thresholds/timeouts are "
            "too aggressive for the application's startup or dependency latency."
        ),
        "remediation": "Adjust readiness probe thresholds within safe bounds or restore the failed dependency.",
        "risks": ["Overly lenient probes can route traffic to unhealthy pods"],
        "validation": [
            "/ready returns 200",
            "Endpoints list contains ready pod IPs",
            "No 5xx increase",
        ],
        "confidence": 0.8,
    },
    "liveness_failure": {
        "summary": "Pods are being restarted because the liveness probe fails.",
        "root_cause": (
            "The liveness endpoint fails or the probe is too aggressive, causing kubelet to "
            "restart an otherwise functional container."
        ),
        "remediation": "Increase the liveness startup grace/failure threshold and verify dependency health.",
        "risks": ["A too-lenient liveness probe can leave a hung process running"],
        "validation": [
            "Restart count stabilises",
            "Liveness endpoint returns 200",
            "No CrashLoopBackOff",
        ],
        "confidence": 0.76,
    },
    "scheduling_failure": {
        "summary": "Pod cannot be scheduled onto a node.",
        "root_cause": (
            "Insufficient allocatable CPU/memory, unsatisfied node affinity/taints, or a "
            "PersistentVolumeClaim that cannot bind."
        ),
        "remediation": "Right-size requests or correct scheduling constraints in Git.",
        "risks": ["Lowering requests too far risks noisy-neighbour contention"],
        "validation": ["Pod leaves Pending", "Scheduler events show successful binding"],
        "confidence": 0.74,
    },
    "http_5xx": {
        "summary": "The application is returning an elevated rate of HTTP 5xx responses.",
        "root_cause": (
            "A recent code or configuration change introduced a server error, or a "
            "downstream dependency is failing."
        ),
        "remediation": "Roll back the most recent risky change or fix the failing dependency path.",
        "risks": [
            "Rollback may lose a desired feature",
            "Root cause may be outside the repository",
        ],
        "validation": [
            "5xx rate returns to baseline",
            "Latency p95 is normal",
            "Synthetic checks pass",
        ],
        "confidence": 0.72,
    },
    "high_memory": {
        "summary": "Container memory usage is approaching or exceeding expected levels.",
        "root_cause": "Traffic growth, cache growth, or a memory leak increased working-set memory.",
        "remediation": "Increase memory limits conservatively or fix the leak before raising limits.",
        "risks": ["Masking a leak with a larger limit", "Node memory pressure"],
        "validation": [
            "Memory plateaus below the limit",
            "No OOMKilled events",
            "Node memory headroom is healthy",
        ],
        "confidence": 0.7,
    },
    "high_cpu": {
        "summary": "Container CPU usage is persistently high.",
        "root_cause": "Increased load, inefficient code, or a runaway loop is consuming CPU.",
        "remediation": "Raise CPU limits only after confirming load, or fix the hot path.",
        "risks": ["CPU throttling if limits stay too low", "Node contention"],
        "validation": ["CPU usage normalises", "Latency p95 acceptable", "No throttling alerts"],
        "confidence": 0.68,
    },
    "deployment_failure": {
        "summary": "A Deployment rollout is not progressing.",
        "root_cause": "New pods fail readiness, image pull, or scheduling, so the rollout cannot complete.",
        "remediation": "Inspect the failing ReplicaSet and correct the underlying pod template in Git.",
        "risks": ["Rollback may be required", "Partial rollout can serve mixed versions"],
        "validation": [
            "Rollout status completes",
            "Available replicas match desired",
            "ArgoCD reports Synced/Healthy",
        ],
        "confidence": 0.75,
    },
    "security_policy_violation": {
        "summary": "A workload manifest violates an admission security policy.",
        "root_cause": "Missing or unsafe securityContext, resource limits, or image registry restrictions.",
        "remediation": "Correct the manifest to satisfy the policy; never weaken the policy itself.",
        "risks": ["Incorrect security settings can break the workload"],
        "validation": [
            "Kyverno CLI policy test passes",
            "Admission succeeds in the cluster",
            "Pod is healthy",
        ],
        "confidence": 0.88,
    },
    "unknown": {
        "summary": "No known incident signature matched the collected evidence.",
        "root_cause": "Insufficient evidence or an unsupported failure mode; human investigation is required.",
        "remediation": "Review the evidence manually before changing production configuration.",
        "risks": ["Acting on an unconfirmed diagnosis may worsen the incident"],
        "validation": ["A human confirms the root cause", "A targeted fix is reviewed"],
        "confidence": 0.3,
    },
}


def _blob(incident: Incident, evidence: Evidence) -> str:
    parts = [incident.alert_name, incident.incident_type, incident.summary]
    for item in evidence.items:
        parts.append(item.summary)
        parts.append(item.error or "")
        data = item.data
        parts.append(data if isinstance(data, str) else json.dumps(data, default=str))
    return " ".join(parts).lower()


def classify(incident: Incident, evidence: Evidence) -> str:
    text = _blob(incident, evidence)
    if any(k in text for k in ("oomkilled", "exit code 137", 'exitcode": 137', "oom kill")):
        return "oom_killed"
    if any(k in text for k in ("crashloopbackoff", "back-off restarting failed container")):
        return "crash_loop"
    if any(k in text for k in ("imagepullbackoff", "errimagepull", "image pull")):
        return "image_pull"
    if any(k in text for k in ("readiness probe", "readiness_fail", "readiness failed")):
        return "readiness_failure"
    if any(k in text for k in ("liveness probe", "liveness_fail", "liveness failed")):
        return "liveness_failure"
    if any(
        k in text
        for k in (
            "unschedulable",
            "failed scheduling",
            "insufficient cpu",
            "insufficient memory",
            "taint",
        )
    ):
        return "scheduling_failure"
    if any(k in text for k in ("securitypolicy", "policy violation", "kyverno")):
        return "security_policy_violation"
    if any(k in text for k in ("5xx", "http 500", "error rate")):
        return "http_5xx"
    if any(k in text for k in ("highmemory", "high memory", "memory usage")):
        return "high_memory"
    if any(k in text for k in ("highcpu", "high cpu", "cpu usage")):
        return "high_cpu"
    if any(k in text for k in ("deployment", "rollout", "progressdeadlineexceeded")):
        return "deployment_failure"
    return "unknown"


def diagnose_with_rules(incident: Incident, evidence: Evidence) -> Diagnosis:
    incident_type = classify(incident, evidence)
    if incident_type == "unknown" and incident.incident_type in _TEMPLATES:
        incident_type = incident.incident_type
    template = _TEMPLATES[incident_type]
    severity = incident.severity
    if incident_type == "unknown" and severity == Severity.CRITICAL:
        severity = Severity.HIGH

    caveats = [
        "Rule-based diagnosis, not a confirmed root cause.",
        f"Rules version {RULES_VERSION}.",
    ]
    if evidence.redactions:
        caveats.append(f"{evidence.redactions} secret-like value(s) were redacted from evidence.")

    risks_raw = template["risks"]
    validation_raw = template["validation"]
    risks = [str(item) for item in risks_raw] if isinstance(risks_raw, list) else []
    validation = [str(item) for item in validation_raw] if isinstance(validation_raw, list) else []

    return Diagnosis(
        incident_type=incident_type,
        severity=severity,
        summary=str(template["summary"]),
        likely_root_cause=str(template["root_cause"]),
        confidence=float(template["confidence"]),  # type: ignore[arg-type]
        remediation_summary=str(template["remediation"]),
        risks=risks,
        validation_steps=validation,
        source="rules",
        caveats=caveats,
    )
