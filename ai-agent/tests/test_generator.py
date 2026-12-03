"""Remediation generator tests, including LLM rejection paths."""

from __future__ import annotations

from src.config import AgentSettings
from src.diagnosis.rules import diagnose_with_rules
from src.llm.base import LLMError, LLMProvider
from src.models import Diagnosis, FileChange, Incident
from src.remediation.generator import RemediationGenerator

from .conftest import VALUES_YAML, make_evidence, make_incident


class FakeLLM(LLMProvider):
    name = "fake"

    def __init__(self, changes: list[FileChange] | None = None, error: bool = False) -> None:
        self.changes = changes or []
        self.error = error

    def analyse(self, incident: Incident, evidence_text: str) -> Diagnosis:  # pragma: no cover
        raise LLMError("not used")

    def propose_changes(
        self,
        incident: Incident,
        evidence_text: str,
        diagnosis: Diagnosis,
        file_contents: dict[str, str],
    ) -> tuple[str, list[FileChange], str, str]:
        if self.error:
            raise LLMError("provider down")
        return "llm change", self.changes, "risk", "revert"


def _oom_diagnosis() -> Diagnosis:
    return diagnose_with_rules(make_incident(), make_evidence("OOMKilled exit code 137"))


def test_known_type_generates_valid_change(settings: AgentSettings) -> None:
    generator = RemediationGenerator(settings)
    proposal = generator.generate(
        make_incident(), make_evidence("OOMKilled"), _oom_diagnosis(), lambda path: VALUES_YAML
    )
    assert proposal.changes
    assert not proposal.manual_review_required


def test_missing_values_file_requires_manual_review(settings: AgentSettings) -> None:
    generator = RemediationGenerator(settings)
    proposal = generator.generate(
        make_incident(), make_evidence(), _oom_diagnosis(), lambda path: None
    )
    assert proposal.manual_review_required
    assert not proposal.changes


def test_unknown_type_without_llm_requires_manual_review(settings: AgentSettings) -> None:
    diagnosis = Diagnosis(
        incident_type="image_pull",
        severity="high",  # type: ignore[arg-type]
        summary="x",
        likely_root_cause="x",
        confidence=0.5,
        remediation_summary="fix image",
    )
    generator = RemediationGenerator(settings)
    proposal = generator.generate(
        make_incident(), make_evidence(), diagnosis, lambda path: VALUES_YAML
    )
    assert proposal.manual_review_required


def test_llm_change_outside_allowed_paths_is_rejected(settings: AgentSettings) -> None:
    bad = FileChange(path=".github/workflows/ci.yml", content="on: push\n", rationale="bad")
    generator = RemediationGenerator(settings, FakeLLM(changes=[bad]))
    diagnosis = Diagnosis(
        incident_type="unknown",
        severity="medium",  # type: ignore[arg-type]
        summary="x",
        likely_root_cause="x",
        confidence=0.4,
        remediation_summary="x",
    )
    proposal = generator.generate(
        make_incident(), make_evidence(), diagnosis, lambda path: VALUES_YAML
    )
    assert proposal.manual_review_required
    assert not proposal.changes


def test_llm_error_falls_back_to_manual(settings: AgentSettings) -> None:
    generator = RemediationGenerator(settings, FakeLLM(error=True))
    diagnosis = Diagnosis(
        incident_type="unknown",
        severity="low",  # type: ignore[arg-type]
        summary="x",
        likely_root_cause="x",
        confidence=0.2,
        remediation_summary="x",
    )
    proposal = generator.generate(
        make_incident(), make_evidence(), diagnosis, lambda path: VALUES_YAML
    )
    assert proposal.manual_review_required
