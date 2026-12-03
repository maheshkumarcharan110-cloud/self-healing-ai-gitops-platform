"""Prometheus metric evidence."""

from __future__ import annotations

import logging

import httpx

from src.config import AgentSettings
from src.models import EvidenceItem, Incident

logger = logging.getLogger("agent.collectors.prometheus")

QUERIES = {
    "restarts_15m": 'sum(increase(kube_pod_container_status_restarts_total{{namespace="{ns}",pod=~"{pod}.*"}}[15m]))',
    "memory_working_set_bytes": 'sum(container_memory_working_set_bytes{{namespace="{ns}",pod=~"{pod}.*"}})',
    "cpu_cores_5m": 'sum(rate(container_cpu_usage_seconds_total{{namespace="{ns}",pod=~"{pod}.*"}}[5m]))',
    "http_5xx_per_second": 'sum(rate(demo_http_requests_total{{status=~"5.."}}[5m]))',
    "http_requests_per_second": "sum(rate(demo_http_requests_total[5m]))",
    "app_up": 'up{namespace="' + "{ns}" + '"}',
}


class PrometheusCollector:
    name = "prometheus"

    def __init__(self, settings: AgentSettings, client: httpx.Client | None = None) -> None:
        self.settings = settings
        self.client = client or httpx.Client(timeout=settings.prometheus_timeout_seconds)

    def collect(self, incident: Incident) -> list[EvidenceItem]:
        if not self.settings.prometheus_enabled:
            return []
        results: dict[str, object] = {}
        errors: list[str] = []
        for name, template in QUERIES.items():
            query = template.format(ns=incident.namespace, pod=incident.resource_name)
            try:
                response = self.client.get(
                    f"{self.settings.prometheus_url.rstrip('/')}/api/v1/query",
                    params={"query": query},
                )
                response.raise_for_status()
                payload = response.json()
                results[name] = payload.get("data", {}).get("result", [])
            except (httpx.HTTPError, ValueError) as exc:
                errors.append(f"{name}: {type(exc).__name__}")
        item = EvidenceItem(
            source="prometheus",
            summary=f"{len(results)} metric queries succeeded",
            data=results,
            reference=self.settings.prometheus_url,
        )
        if errors:
            item.error = "; ".join(errors)
        return [item]
