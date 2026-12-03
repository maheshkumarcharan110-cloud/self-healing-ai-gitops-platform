"""Typed domain models shared by collectors, diagnosis, and remediation."""

from __future__ import annotations

import enum
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(UTC)


class Severity(enum.StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class IncidentStatus(enum.StrEnum):
    DETECTED = "detected"
    DIAGNOSED = "diagnosed"
    PROPOSED = "proposed"
    DRY_RUN = "dry_run"
    PR_OPENED = "pr_opened"
    FAILED = "failed"
    BLOCKED = "blocked"


class EvidenceItem(BaseModel):
    source: str
    summary: str
    data: Any = None
    reference: str | None = None
    error: str | None = None


class Evidence(BaseModel):
    items: list[EvidenceItem] = Field(default_factory=list)
    redactions: int = 0
    collected_at: datetime = Field(default_factory=utcnow)

    def add(self, item: EvidenceItem) -> None:
        self.items.append(item)

    def text_for_prompt(self, max_chars: int) -> str:
        import json

        chunks: list[str] = []
        for item in self.items:
            body = item.data if isinstance(item.data, str) else json.dumps(item.data, default=str)
            chunks.append(f"### {item.source}: {item.summary}\n{body}")
        text = "\n\n".join(chunks)
        return text[:max_chars]


class Diagnosis(BaseModel):
    incident_type: str
    severity: Severity
    summary: str
    likely_root_cause: str
    confidence: float = Field(ge=0.0, le=1.0)
    remediation_summary: str
    risks: list[str] = Field(default_factory=list)
    validation_steps: list[str] = Field(default_factory=list)
    source: Literal["rules", "llm"] = "rules"
    caveats: list[str] = Field(default_factory=list)


class FileChange(BaseModel):
    path: str
    content: str
    rationale: str


class RemediationProposal(BaseModel):
    summary: str
    changes: list[FileChange] = Field(default_factory=list)
    risk: str
    rollback: str
    validation_steps: list[str] = Field(default_factory=list)
    manual_review_required: bool = False


class Incident(BaseModel):
    id: str
    detected_at: datetime = Field(default_factory=utcnow)
    alert_name: str
    incident_type: str
    severity: Severity
    namespace: str
    resource_kind: str = "Pod"
    resource_name: str
    summary: str
    labels: dict[str, str] = Field(default_factory=dict)
    annotations: dict[str, str] = Field(default_factory=dict)
    status: IncidentStatus = IncidentStatus.DETECTED
    fingerprint: str | None = None


class IncidentReport(BaseModel):
    incident: Incident
    evidence: Evidence
    diagnosis: Diagnosis
    proposal: RemediationProposal
    branch: str | None = None
    pull_request_url: str | None = None
    ci_status: str = "pending"
    deployment_status: str = "not_started"
    recovery_status: str = "not_verified"
    audit_reference: str | None = None
    generated_at: datetime = Field(default_factory=utcnow)
