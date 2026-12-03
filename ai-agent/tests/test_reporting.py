"""Report rendering tests."""

from __future__ import annotations

from src.diagnosis.rules import diagnose_with_rules
from src.models import IncidentReport, RemediationProposal
from src.reporting.report import pr_body, pr_title, render_report

from .conftest import make_evidence, make_incident


def _report() -> IncidentReport:
    incident = make_incident()
    evidence = make_evidence("CrashLoopBackOff with token ghp_secretredacted")
    evidence.redactions = 2
    diagnosis = diagnose_with_rules(incident, evidence)
    proposal = RemediationProposal(
        summary="adjust config",
        changes=[],
        risk="service restart",
        rollback="revert PR",
        validation_steps=["check pods"],
    )
    return IncidentReport(
        incident=incident, evidence=evidence, diagnosis=diagnosis, proposal=proposal
    )


def test_report_has_required_sections() -> None:
    content = render_report(_report())
    for heading in (
        "# Incident Report",
        "## Diagnosis",
        "## Proposed remediation",
        "## Risk",
        "## Rollback",
        "## Validation steps",
        "## Human approval checklist",
        "## Evidence",
    ):
        assert heading in content
    assert "Redactions applied: **2**" in content


def test_pr_title_identifies_incident() -> None:
    title = pr_title(_report())
    assert "INC-TEST-0001" in title
    assert "crash_loop" in title


def test_pr_body_is_full_report() -> None:
    report = _report()
    assert pr_body(report) == render_report(report)


def test_report_escapes_code_fences() -> None:
    report = _report()
    report.evidence.items[0].data = "```danger```"
    assert "'''danger'''" in render_report(report)
