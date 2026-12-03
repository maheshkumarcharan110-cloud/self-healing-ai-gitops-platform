"""Kubernetes evidence collection.

The agent's service account can read pods, events, logs, deployments, and
ReplicaSets in its own namespace.  It cannot read Secrets.
"""

from __future__ import annotations

import logging
from typing import Any

from src.config import AgentSettings
from src.models import EvidenceItem, Incident

logger = logging.getLogger("agent.collectors.kubernetes")

MAX_EVENTS = 40


class KubernetesCollector:
    name = "kubernetes"

    def __init__(self, settings: AgentSettings) -> None:
        self.settings = settings

    def _clients(self) -> tuple[Any, Any]:
        # Imported lazily so unit tests and dry runs do not require a cluster.
        from kubernetes import client, config

        if self.settings.kubernetes_in_cluster:
            config.load_incluster_config()  # type: ignore[no-untyped-call]
        else:
            config.load_kube_config(  # type: ignore[no-untyped-call]
                config_file=self.settings.kubeconfig_path
            )
        return client.CoreV1Api(), client.AppsV1Api()

    def collect(self, incident: Incident) -> list[EvidenceItem]:
        items: list[EvidenceItem] = []
        try:
            core, apps = self._clients()
        except Exception as exc:  # noqa: BLE001 - degrade, never crash the agent
            logger.warning("kubernetes client unavailable", exc_info=True)
            return [
                EvidenceItem(
                    source="kubernetes",
                    summary="Kubernetes API unavailable",
                    error=f"{type(exc).__name__}: {exc}",
                )
            ]

        namespace = incident.namespace
        pod = self._find_pod(core, namespace, incident)
        if pod is None:
            items.append(
                EvidenceItem(
                    source="kubernetes",
                    summary="Pod not found",
                    data={"namespace": namespace, "resource": incident.resource_name},
                )
            )
            return items

        pod_name = pod.metadata.name
        items.append(
            EvidenceItem(
                source="pod",
                summary=f"Status of pod {pod_name}",
                data=self._summarise_pod(pod),
                reference=f"kubectl -n {namespace} describe pod {pod_name}",
            )
        )
        items.append(self._events(core, namespace, pod_name))
        items.append(self._logs(core, namespace, pod_name))

        deployment = self._deployment(apps, namespace, incident)
        if deployment is not None:
            items.append(
                EvidenceItem(
                    source="deployment",
                    summary=f"Deployment {deployment.metadata.name}",
                    data=self._summarise_deployment(deployment),
                )
            )
        return items

    # ------------------------------------------------------------------ helpers
    def _find_pod(self, core: Any, namespace: str, incident: Incident) -> Any | None:
        pods = core.list_namespaced_pod(
            namespace=namespace, label_selector=self.settings.app_label_selector
        ).items
        if not pods:
            return None
        for pod in pods:
            if pod.metadata.name == incident.resource_name:
                return pod
        # Prefer a failing pod, then the newest.
        for pod in pods:
            waiting = [
                cs.state.waiting.reason
                for cs in (pod.status.container_statuses or [])
                if cs.state and cs.state.waiting
            ]
            if waiting:
                return pod
        return pods[-1]

    @staticmethod
    def _summarise_pod(pod: Any) -> dict[str, Any]:
        status = pod.status
        containers = []
        for cs in status.container_statuses or []:
            state: dict[str, Any] = {}
            if cs.state:
                if cs.state.waiting:
                    state["waiting"] = {
                        "reason": cs.state.waiting.reason,
                        "message": cs.state.waiting.message,
                    }
                if cs.state.running:
                    state["running"] = {"startedAt": str(cs.state.running.started_at)}
                if cs.state.terminated:
                    state["terminated"] = {
                        "reason": cs.state.terminated.reason,
                        "exitCode": cs.state.terminated.exit_code,
                        "message": cs.state.terminated.message,
                    }
            last_state: dict[str, Any] = {}
            if cs.last_state and cs.last_state.terminated:
                last_state = {
                    "reason": cs.last_state.terminated.reason,
                    "exitCode": cs.last_state.terminated.exit_code,
                }
            containers.append(
                {
                    "name": cs.name,
                    "ready": cs.ready,
                    "restartCount": cs.restart_count,
                    "image": cs.image,
                    "state": state,
                    "lastState": last_state,
                    "resources": {
                        "requests": cs.resources.requests if cs.resources else None,
                        "limits": cs.resources.limits if cs.resources else None,
                    },
                }
            )
        return {
            "phase": status.phase,
            "podIP": status.pod_ip,
            "node": pod.spec.node_name,
            "conditions": [
                {"type": c.type, "status": c.status, "reason": c.reason, "message": c.message}
                for c in (status.conditions or [])
            ],
            "containers": containers,
        }

    @staticmethod
    def _summarise_deployment(deployment: Any) -> dict[str, Any]:
        spec_containers = []
        for c in deployment.spec.template.spec.containers:
            spec_containers.append(
                {
                    "name": c.name,
                    "image": c.image,
                    "resources": {
                        "requests": c.resources.requests if c.resources else None,
                        "limits": c.resources.limits if c.resources else None,
                    },
                    "readinessProbe": getattr(c, "readiness_probe", None) is not None,
                    "livenessProbe": getattr(c, "liveness_probe", None) is not None,
                }
            )
        return {
            "replicas": deployment.spec.replicas,
            "readyReplicas": deployment.status.ready_replicas,
            "availableReplicas": deployment.status.available_replicas,
            "updatedReplicas": deployment.status.updated_replicas,
            "conditions": [
                {"type": c.type, "status": c.status, "reason": c.reason, "message": c.message}
                for c in (deployment.status.conditions or [])
            ],
            "containers": spec_containers,
        }

    def _events(self, core: Any, namespace: str, pod_name: str) -> EvidenceItem:
        try:
            events = core.list_namespaced_event(
                namespace=namespace,
                field_selector=f"involvedObject.name={pod_name}",
                limit=MAX_EVENTS,
            ).items
            data = [
                {
                    "type": e.type,
                    "reason": e.reason,
                    "message": e.message,
                    "count": e.count,
                    "firstTimestamp": str(e.first_timestamp),
                    "lastTimestamp": str(e.last_timestamp),
                }
                for e in events
            ]
            return EvidenceItem(
                source="events",
                summary=f"{len(data)} Kubernetes events for {pod_name}",
                data=data,
                reference=(
                    f"kubectl -n {namespace} get events "
                    f"--field-selector involvedObject.name={pod_name}"
                ),
            )
        except Exception as exc:  # noqa: BLE001
            return EvidenceItem(
                source="events", summary="Failed to read events", error=type(exc).__name__
            )

    def _logs(self, core: Any, namespace: str, pod_name: str) -> EvidenceItem:
        try:
            logs = core.read_namespaced_pod_log(
                name=pod_name,
                namespace=namespace,
                tail_lines=self.settings.max_log_lines,
                timestamps=True,
            )
            return EvidenceItem(
                source="logs",
                summary=f"Last {self.settings.max_log_lines} log lines from {pod_name}",
                data=logs,
                reference=(
                    f"kubectl -n {namespace} logs {pod_name} --tail={self.settings.max_log_lines}"
                ),
            )
        except Exception as exc:  # noqa: BLE001
            # Crash-looping containers often only expose previous logs.
            try:
                logs = core.read_namespaced_pod_log(
                    name=pod_name,
                    namespace=namespace,
                    tail_lines=self.settings.max_log_lines,
                    previous=True,
                    timestamps=True,
                )
                return EvidenceItem(
                    source="logs",
                    summary=f"Previous container logs from {pod_name}",
                    data=logs,
                    reference=f"kubectl -n {namespace} logs {pod_name} --previous",
                )
            except Exception:  # noqa: BLE001
                return EvidenceItem(
                    source="logs",
                    summary="Failed to read logs",
                    error=f"{type(exc).__name__}: {exc}",
                )

    def _deployment(self, apps: Any, namespace: str, incident: Incident) -> Any | None:
        candidates = [incident.resource_name]
        if incident.resource_name.endswith("-") is False:
            candidates.append(incident.resource_name.rsplit("-", 1)[0])
        for name in dict.fromkeys(candidates):
            try:
                return apps.read_namespaced_deployment(name=name, namespace=namespace)
            except Exception as exc:  # noqa: BLE001
                logger.debug(
                    "deployment not readable", extra={"name": name, "error": type(exc).__name__}
                )
                continue
        return None
