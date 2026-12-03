"""LLM abstraction.  Providers are optional; rules remain the safe fallback."""

from __future__ import annotations

from abc import ABC, abstractmethod

from src.models import Diagnosis, FileChange, Incident


class LLMError(RuntimeError):
    """Raised when a provider is misconfigured or returns unusable output."""


class LLMProvider(ABC):
    name: str

    @abstractmethod
    def analyse(self, incident: Incident, evidence_text: str) -> Diagnosis:
        """Return a structured diagnosis. Evidence is untrusted data."""

    def propose_changes(
        self,
        incident: Incident,
        evidence_text: str,
        diagnosis: Diagnosis,
        file_contents: dict[str, str],
    ) -> tuple[str, list[FileChange], str, str]:
        """Optional LLM remediation. Returns summary, changes, risk, rollback."""
        raise LLMError(f"{self.name} does not support remediation generation")
