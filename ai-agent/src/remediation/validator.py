"""Safety validation for AI-proposed configuration changes.

The validator is a hard boundary: a change is only eligible for a PR if it
touches allow-listed GitOps files and cannot weaken security controls.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

import yaml

from src.config import AgentSettings
from src.models import RemediationProposal

DENIED_PREFIXES = (
    ".github/",
    "security/",
    "kubernetes/policies/",
    "gitops/argocd/",
    "scripts/",
    "app/src/",
    "ai-agent/",
)
DENIED_NAMES = {
    "Dockerfile",
    ".env",
    ".env.example",
    "kubeconfig",
    "id_rsa",
    "id_ed25519",
}
SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
]
FORBIDDEN_YAML_KEYS = {
    "privileged": True,
    "hostNetwork": True,
    "hostPID": True,
    "hostIPC": True,
    "allowPrivilegeEscalation": True,
    "runAsNonRoot": False,
}
FORBIDDEN_CAPABILITIES = {"SYS_ADMIN", "NET_ADMIN", "SYS_PTRACE", "ALL"}


class RemediationValidationError(ValueError):
    def __init__(self, violations: list[str]) -> None:
        self.violations = violations
        super().__init__("; ".join(violations))


def _normalise(path: str) -> str:
    return str(PurePosixPath(path))


def _check_path(path: str, settings: AgentSettings, violations: list[str]) -> None:
    normalised = _normalise(path)
    if path.startswith("/") or ".." in PurePosixPath(path).parts:
        violations.append(f"{path}: absolute paths and traversal are forbidden")
        return
    if PurePosixPath(normalised).name in DENIED_NAMES:
        violations.append(f"{path}: file is on the deny list")
    if any(normalised.startswith(prefix) for prefix in DENIED_PREFIXES):
        violations.append(f"{path}: directory is protected from AI changes")
    if not any(normalised.startswith(prefix) for prefix in settings.allowed_path_list):
        violations.append(f"{path}: not under an allowed path {settings.allowed_path_list}")


def _walk_yaml(node: object, path: str, violations: list[str]) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            key_str = str(key)
            if key_str in FORBIDDEN_YAML_KEYS and value is FORBIDDEN_YAML_KEYS[key_str]:
                violations.append(f"{path}: forbidden value {key_str}: {value}")
            if (
                key_str == "seccompProfile"
                and isinstance(value, dict)
                and value.get("type") == "Unconfined"
            ):
                violations.append(f"{path}: seccompProfile must not be Unconfined")
            if key_str == "validationFailureAction" and str(value).lower() == "audit":
                violations.append(f"{path}: weakening Kyverno enforcement is forbidden")
            if key_str == "capabilities" and isinstance(value, dict):
                for cap in value.get("add", []) or []:
                    if str(cap).upper() in FORBIDDEN_CAPABILITIES:
                        violations.append(f"{path}: forbidden capability {cap}")
            _walk_yaml(value, f"{path}.{key_str}", violations)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            _walk_yaml(value, f"{path}[{index}]", violations)


def validate_change_content(change_path: str, content: str, settings: AgentSettings) -> list[str]:
    violations: list[str] = []
    _check_path(change_path, settings, violations)
    if len(content.encode("utf-8")) > settings.max_file_bytes:
        violations.append(f"{change_path}: content exceeds {settings.max_file_bytes} bytes")
    for pattern in SECRET_PATTERNS:
        if pattern.search(content):
            violations.append(f"{change_path}: content looks like it contains a secret")
            break
    if re.search(r"image:\s*\S+:latest\b", content) or re.search(
        r"^\s*tag:\s*[\"']?latest[\"']?\s*$", content, re.MULTILINE
    ):
        violations.append(f"{change_path}: mutable ':latest' image tag is forbidden")
    if change_path.endswith((".yaml", ".yml")):
        try:
            documents = list(yaml.safe_load_all(content))
        except yaml.YAMLError as exc:
            violations.append(f"{change_path}: invalid YAML ({exc.__class__.__name__})")
            return violations
        for document in documents:
            _walk_yaml(document, change_path, violations)
    return violations


def validate_proposal(
    proposal: RemediationProposal, settings: AgentSettings
) -> RemediationProposal:
    violations: list[str] = []
    if proposal.manual_review_required and not proposal.changes:
        return proposal
    if not proposal.changes:
        violations.append("proposal contains no file changes")
    if len(proposal.changes) > settings.max_files_changed:
        violations.append(
            f"proposal changes {len(proposal.changes)} files; limit is {settings.max_files_changed}"
        )
    seen: set[str] = set()
    for change in proposal.changes:
        if change.path in seen:
            violations.append(f"{change.path}: duplicate change")
        seen.add(change.path)
        violations.extend(validate_change_content(change.path, change.content, settings))
    if violations:
        raise RemediationValidationError(violations)
    return proposal
