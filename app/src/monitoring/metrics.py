"""Prometheus metric definitions.

Metrics are registered once at import time.  Labels are deliberately bounded:
the HTTP path label uses the matched route template (e.g. ``/api/info``), never
raw user input.
"""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

HTTP_REQUESTS = Counter(
    "demo_http_requests_total",
    "Total HTTP requests handled by the demo API.",
    ("method", "path", "status"),
)

HTTP_DURATION = Histogram(
    "demo_http_request_duration_seconds",
    "HTTP request latency in seconds.",
    ("method", "path"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)

HTTP_IN_PROGRESS = Gauge(
    "demo_http_requests_in_progress",
    "HTTP requests currently being processed.",
    ("method",),
)

APP_INFO = Gauge(
    "demo_app_info",
    "Static application metadata (value is always 1).",
    ("version", "environment"),
)

READINESS = Gauge(
    "demo_readiness_status",
    "1 when the instance reports ready, 0 otherwise.",
)

DEMO_FAULTS_ACTIVE = Gauge(
    "demo_faults_active",
    "1 when a demo fault mode is active.",
    ("mode",),
)


def initialise_static_metrics(version: str, environment: str) -> None:
    APP_INFO.labels(version=version, environment=environment).set(1)
