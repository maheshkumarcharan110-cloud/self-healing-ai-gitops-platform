"""End-to-end workflow tests with injected fakes (no cluster required)."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.audit.logger import AuditLogger
from src.config import AgentSettings
from src.diagnosis.rules import diagnose_with_rules
from src.github.client import GitHubAPIError, PullRequestResult
from src.models import (
    Diagnosis,
    Evidence,
    Incident,
    IncidentStatus,
    RemediationProposal,
)
from src.workflow import IncidentWorkflow

from .conftest import VALUES_YAML, build_settings, make_evidence, make_incident


class FakeEvidenceService:
    def collect(self, incident: Incident) -> Evidence:
        return make_evidence("OOMKilled exit code 137")


class FakeDiagnosisEngine:
    def diagnose(self, incident: Incident, evidence: Evidence) -> Diagnosis:
        return diagnose_with_rules(incident, evidence)


class FakeGenerator:
    def __init__(self, manual: bool = False) -> None:
        self.manual = manual

    def generate(self, incident, evidence, diagnosis, file_reader) -> RemediationProposal:
        return RemediationProposal(
            summary="raise memory",
            changes=[]
            if self.manual
            else [
                {
                    "path": "gitops/environments/production/app-values.yaml",
                    "content": VALUES_YAML,
                    "rationale": "test",
                }
            ],
            risk="risk",
            rollback="revert",
            manual_review_required=self.manual,
        )


class FakePRManager:
    def __init__(self, error: bool = False) -> None:
        self.error = error
        self.calls = 0

    def open(self, incident, proposal, title, body):
        self.calls += 1
        if self.error:
            raise GitHubAPIError(500, "boom")
        return PullRequestResult(99, "https://github.com/example/repo/pull/99", "ai-fix/x")


def _workflow(settings: AgentSettings, manual: bool = False, error: bool = False):
    pr = FakePRManager(error=error)
    workflow = IncidentWorkflow(
        settings,
        evidence_service=FakeEvidenceService(),  # type: ignore[arg-type]
        diagnosis_engine=FakeDiagnosisEngine(),  # type: ignore[arg-type]
        generator=FakeGenerator(manual=manual),  # type: ignore[arg-type]
        pr_manager=pr,  # type: ignore[arg-type]
        audit=AuditLogger(settings.audit_log_path),
        file_reader=lambda path: VALUES_YAML,
    )
    return workflow, pr


def test_dry_run_workflow(settings: AgentSettings) -> None:
    workflow, pr = _workflow(settings)
    report = workflow.process(make_incident())
    assert report.incident.status == IncidentStatus.DRY_RUN
    assert pr.calls == 0
    assert report.diagnosis.incident_type == "oom_killed"
    assert Path(settings.report_dir, "INC-TEST-0001.md").is_file()
    assert Path(settings.audit_log_path).read_text().count("incident_detected") == 1


def test_manual_review_workflow(settings: AgentSettings) -> None:
    workflow, pr = _workflow(settings, manual=True)
    report = workflow.process(make_incident())
    assert report.incident.status == IncidentStatus.BLOCKED
    assert pr.calls == 0


def test_pr_workflow(tmp_path) -> None:
    settings = build_settings(tmp_path, dry_run=False)
    workflow, pr = _workflow(settings)
    report = workflow.process(make_incident())
    assert report.incident.status == IncidentStatus.PR_OPENED
    assert report.pull_request_url and report.pull_request_url.endswith("/pull/99")
    assert pr.calls == 1
    assert workflow.get(report.incident.id) is report
    assert workflow.recent()[0] is report


def test_github_failure_marks_failed(tmp_path) -> None:
    settings = build_settings(tmp_path, dry_run=False)
    workflow, _ = _workflow(settings, error=True)
    report = workflow.process(make_incident())
    assert report.incident.status == IncidentStatus.FAILED


def test_report_contains_human_approval_checklist(settings: AgentSettings) -> None:
    workflow, _ = _workflow(settings)
    workflow.process(make_incident())
    content = Path(settings.report_dir, "INC-TEST-0001.md").read_text()
    assert "Human approval checklist" in content
    assert "agent never merges" in content
    assert "Rollback" in content


def test_workflow_propagates_unexpected_failure(settings: AgentSettings) -> None:
    class ExplodingEvidence:
        def collect(self, incident):
            raise RuntimeError("collector exploded")

    workflow = IncidentWorkflow(
        settings,
        evidence_service=ExplodingEvidence(),  # type: ignore[arg-type]
        diagnosis_engine=FakeDiagnosisEngine(),  # type: ignore[arg-type]
        generator=FakeGenerator(),  # type: ignore[arg-type]
        pr_manager=FakePRManager(),  # type: ignore[arg-type]
        audit=AuditLogger(settings.audit_log_path),
        file_reader=lambda path: VALUES_YAML,
    )
    with pytest.raises(RuntimeError, match="collector exploded"):
        workflow.process(make_incident())
