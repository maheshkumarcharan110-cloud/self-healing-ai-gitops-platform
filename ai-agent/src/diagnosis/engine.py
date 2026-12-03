"""Diagnosis orchestration with LLM guardrails and rule-based fallback."""

from __future__ import annotations

import logging

from src.config import AgentSettings
from src.diagnosis.rules import diagnose_with_rules
from src.llm.base import LLMError, LLMProvider
from src.models import Diagnosis, Evidence, Incident, Severity

logger = logging.getLogger("agent.diagnosis")

_SEVERITY_RANK = {Severity.LOW: 0, Severity.MEDIUM: 1, Severity.HIGH: 2, Severity.CRITICAL: 3}


class DiagnosisEngine:
    def __init__(self, settings: AgentSettings, llm: LLMProvider | None = None) -> None:
        self.settings = settings
        self.llm = llm

    def diagnose(self, incident: Incident, evidence: Evidence) -> Diagnosis:
        rules_diagnosis = diagnose_with_rules(incident, evidence)
        if self.llm is None:
            return rules_diagnosis

        evidence_text = evidence.text_for_prompt(self.settings.llm_max_evidence_chars)
        try:
            llm_diagnosis = self.llm.analyse(incident, evidence_text)
        except LLMError as exc:
            logger.warning("LLM diagnosis failed; using rules", extra={"error": str(exc)})
            rules_diagnosis.caveats.append("LLM provider failed; deterministic fallback used.")
            return rules_diagnosis

        if llm_diagnosis.incident_type == "unknown" and rules_diagnosis.incident_type != "unknown":
            rules_diagnosis.caveats.append(
                "LLM returned unknown; deterministic signature matched instead."
            )
            return rules_diagnosis

        # Never let the model under-state severity relative to the alert.
        if _SEVERITY_RANK[llm_diagnosis.severity] < _SEVERITY_RANK[incident.severity]:
            llm_diagnosis.severity = incident.severity
        llm_diagnosis.caveats.append(
            f"Rule-based cross-check suggested: {rules_diagnosis.incident_type}."
        )
        if evidence.redactions:
            llm_diagnosis.caveats.append(
                f"{evidence.redactions} secret-like value(s) redacted before prompting."
            )
        return llm_diagnosis
