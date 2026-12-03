"""Prometheus metrics exposed by the agent."""

from __future__ import annotations

from prometheus_client import Counter, Histogram

INCIDENTS = Counter(
    "ai_agent_incidents_total",
    "Incidents processed by the AI agent.",
    ("incident_type", "severity", "status"),
)
DIAGNOSES = Counter(
    "ai_agent_diagnoses_total",
    "Diagnoses produced, by source.",
    ("source",),
)
PRS = Counter(
    "ai_agent_pull_requests_total",
    "Remediation pull request outcomes.",
    ("result",),
)
PROCESSING = Histogram(
    "ai_agent_processing_seconds",
    "End-to-end incident processing time.",
    buckets=(0.5, 1, 2, 5, 10, 20, 30, 60, 120),
)
