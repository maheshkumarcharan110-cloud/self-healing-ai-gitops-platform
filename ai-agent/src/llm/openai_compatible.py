"""OpenAI-compatible chat-completions provider (works with many vendors)."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from src.config import AgentSettings
from src.llm.base import LLMError, LLMProvider
from src.llm.prompts import REMEDIATION_SYSTEM_PROMPT, SYSTEM_PROMPT, diagnosis_prompt
from src.models import Diagnosis, FileChange, Incident

_JSON_BLOCK = re.compile(r"\{.*\}", re.S)


def extract_json(text: str) -> dict[str, Any]:
    """Parse JSON from a model response, tolerating markdown fences."""
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = re.sub(r"^```[a-zA-Z]*\s*", "", candidate)
        candidate = re.sub(r"\s*```$", "", candidate)
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        match = _JSON_BLOCK.search(candidate)
        if not match:
            raise LLMError("model response contained no JSON object") from None
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise LLMError("model response was not valid JSON") from exc
    if not isinstance(parsed, dict):
        raise LLMError("model response JSON was not an object")
    return parsed


def _incident_summary(incident: Incident) -> str:
    return (
        f"id={incident.id}\nalert={incident.alert_name}\ntype={incident.incident_type}\n"
        f"severity={incident.severity.value}\nnamespace={incident.namespace}\n"
        f"resource={incident.resource_kind}/{incident.resource_name}\nsummary={incident.summary}"
    )


class OpenAICompatibleProvider(LLMProvider):
    name = "openai-compatible"

    def __init__(self, settings: AgentSettings, client: httpx.Client | None = None) -> None:
        if not settings.llm_base_url or not settings.llm_model or not settings.llm_api_key:
            raise LLMError("LLM base URL, model, and API key are all required")
        self.settings = settings
        self.client = client or httpx.Client(timeout=settings.llm_timeout_seconds)

    def _chat(self, system: str, user: str) -> dict[str, Any]:
        url = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
        try:
            response = self.client.post(
                url,
                headers={
                    "Authorization": f"Bearer {self.settings.llm_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.settings.llm_model,
                    "temperature": 0.1,
                    "max_tokens": 1200,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                },
            )
        except httpx.HTTPError as exc:
            raise LLMError(f"LLM request failed: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise LLMError(f"LLM returned HTTP {response.status_code}")
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError) as exc:
            raise LLMError("LLM response shape was invalid") from exc
        return extract_json(content)

    def analyse(self, incident: Incident, evidence_text: str) -> Diagnosis:
        payload = self._chat(
            SYSTEM_PROMPT, diagnosis_prompt(_incident_summary(incident), evidence_text)
        )
        payload.pop("source", None)
        payload["confidence"] = min(max(float(payload.get("confidence", 0.5)), 0.0), 0.9)
        try:
            diagnosis = Diagnosis(**payload, source="llm")
        except Exception as exc:  # noqa: BLE001 - convert validation failure
            raise LLMError(f"LLM diagnosis failed validation: {exc}") from exc
        diagnosis.caveats.append("LLM-generated diagnosis; requires human confirmation.")
        return diagnosis

    def propose_changes(
        self,
        incident: Incident,
        evidence_text: str,
        diagnosis: Diagnosis,
        file_contents: dict[str, str],
    ) -> tuple[str, list[FileChange], str, str]:
        rendered_files = "\n\n".join(
            f'<file path="{path}">\n{content}\n</file>' for path, content in file_contents.items()
        )
        user = (
            f"Incident: {_incident_summary(incident)}\n"
            f"Likely cause: {diagnosis.likely_root_cause}\n\n"
            f'<evidence untrusted="true">\n{evidence_text}\n</evidence>\n\n'
            f"Allowed current files:\n{rendered_files}"
        )
        payload = self._chat(REMEDIATION_SYSTEM_PROMPT, user)
        changes = [FileChange(**change) for change in payload.get("changes", [])]
        return (
            str(payload.get("summary", diagnosis.remediation_summary)),
            changes,
            str(payload.get("risk", "Unreviewed LLM-generated change")),
            str(payload.get("rollback", "Revert the remediation pull request.")),
        )
