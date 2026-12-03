"""Remediation generation with validation and a manual-review escape hatch."""

from __future__ import annotations

import logging
from collections.abc import Callable

from src.config import AgentSettings
from src.llm.base import LLMError, LLMProvider
from src.models import Diagnosis, Evidence, Incident, RemediationProposal
from src.remediation.templates import TemplateError, build_template
from src.remediation.validator import (
    RemediationValidationError,
    validate_proposal,
)

logger = logging.getLogger("agent.remediation")

FileReader = Callable[[str], str | None]

_TEMPLATE_TYPES = {
    "oom_killed",
    "high_memory",
    "crash_loop",
    "readiness_failure",
    "liveness_failure",
    "deployment_failure",
    "security_policy_violation",
}


def manual_proposal(diagnosis: Diagnosis, reason: str) -> RemediationProposal:
    return RemediationProposal(
        summary=f"Manual review required: {diagnosis.remediation_summary}",
        changes=[],
        risk=diagnosis.risks[0]
        if diagnosis.risks
        else "Unverified change may worsen the incident.",
        rollback="No change was made; there is nothing to roll back.",
        validation_steps=list(diagnosis.validation_steps),
        manual_review_required=True,
    )


class RemediationGenerator:
    def __init__(self, settings: AgentSettings, llm: LLMProvider | None = None) -> None:
        self.settings = settings
        self.llm = llm

    def generate(
        self,
        incident: Incident,
        evidence: Evidence,
        diagnosis: Diagnosis,
        file_reader: FileReader,
    ) -> RemediationProposal:
        values_text = file_reader(self.settings.values_file)
        if values_text is None:
            return manual_proposal(diagnosis, "GitOps values file could not be read")

        if diagnosis.incident_type in _TEMPLATE_TYPES:
            try:
                proposal = build_template(incident, diagnosis, values_text, self.settings)
                return validate_proposal(proposal, self.settings)
            except (TemplateError, RemediationValidationError) as exc:
                logger.warning("template remediation rejected", extra={"error": str(exc)})
                return manual_proposal(diagnosis, f"Template remediation rejected: {exc}")

        # Unknown signature: ask the LLM (if present) for a bounded change.
        if self.llm is not None:
            try:
                summary, changes, risk, rollback = self.llm.propose_changes(
                    incident,
                    evidence.text_for_prompt(self.settings.llm_max_evidence_chars),
                    diagnosis,
                    {self.settings.values_file: values_text},
                )
                proposal = RemediationProposal(
                    summary=summary,
                    changes=changes,
                    risk=risk,
                    rollback=rollback,
                    validation_steps=list(diagnosis.validation_steps),
                    manual_review_required=not changes,
                )
                return validate_proposal(proposal, self.settings)
            except (LLMError, RemediationValidationError) as exc:
                logger.warning("LLM remediation rejected", extra={"error": str(exc)})
                return manual_proposal(diagnosis, f"LLM remediation rejected: {exc}")

        return manual_proposal(diagnosis, "No safe deterministic remediation template matched")
