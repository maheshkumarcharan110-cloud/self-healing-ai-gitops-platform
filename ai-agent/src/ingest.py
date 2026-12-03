"""Convert Alertmanager payloads into incidents."""

from __future__ import annotations

import time
import uuid
from threading import Lock
from typing import Any

from src.config import AgentSettings
from src.models import Incident, Severity

_SEVERITY_MAP = {
    "critical": Severity.CRITICAL,
    "page": Severity.CRITICAL,
    "warning": Severity.HIGH,
    "high": Severity.HIGH,
    "info": Severity.LOW,
    "low": Severity.LOW,
}

_ALERT_TYPE_HINTS = {
    "kubepodcrashlooping": "crash_loop",
    "kubepodnotready": "readiness_failure",
    "kubecontainerwaiting": "crash_loop",
    "kubememoryhigh": "high_memory",
    "kubecpuhigh": "high_cpu",
    "kubepodoomkilled": "oom_killed",
    "demoapierrorrate": "http_5xx",
    "demoapilatency": "http_5xx",
    "demoapiunavailable": "deployment_failure",
}


def _hint_for(alert_name: str, labels: dict[str, str]) -> str:
    explicit = labels.get("incident_type") or labels.get("reason")
    if explicit:
        return explicit.lower().replace("-", "_")
    key = alert_name.lower().replace("-", "").replace("_", "").replace(" ", "")
    return _ALERT_TYPE_HINTS.get(key, alert_name.lower() or "unknown")


def incident_from_alert(alert: dict[str, Any], settings: AgentSettings) -> Incident:
    labels = {str(k): str(v) for k, v in (alert.get("labels") or {}).items()}
    annotations = {str(k): str(v) for k, v in (alert.get("annotations") or {}).items()}
    alert_name = labels.get("alertname", "UnknownAlert")
    namespace = labels.get("namespace", settings.namespace)
    resource = (
        labels.get("pod")
        or labels.get("deployment")
        or labels.get("container")
        or labels.get("job")
        or "unknown"
    )
    incident_id = f"INC-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}-{uuid.uuid4().hex[:6]}"
    return Incident(
        id=incident_id,
        alert_name=alert_name,
        incident_type=_hint_for(alert_name, labels),
        severity=_SEVERITY_MAP.get(labels.get("severity", "").lower(), Severity.MEDIUM),
        namespace=namespace,
        resource_kind=labels.get("kind", "Pod"),
        resource_name=resource,
        summary=annotations.get("summary")
        or annotations.get("description")
        or f"{alert_name} in {namespace}",
        labels=labels,
        annotations=annotations,
        fingerprint=alert.get("fingerprint"),
    )


class DedupeCache:
    """Small in-memory TTL cache. Enough for a single-replica portfolio demo."""

    def __init__(self, ttl_seconds: int) -> None:
        self.ttl = ttl_seconds
        self._seen: dict[str, float] = {}
        self._lock = Lock()

    def first_seen(self, key: str) -> bool:
        if self.ttl <= 0:
            return True
        now = time.monotonic()
        with self._lock:
            expired = [k for k, ts in self._seen.items() if now - ts > self.ttl]
            for k in expired:
                del self._seen[k]
            if key in self._seen:
                return False
            self._seen[key] = now
            return True
