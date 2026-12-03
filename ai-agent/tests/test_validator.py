"""Remediation validator tests: the hard safety boundary."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.config import AgentSettings
from src.models import FileChange, RemediationProposal
from src.remediation.validator import (
    RemediationValidationError,
    validate_change_content,
    validate_proposal,
)

from .conftest import VALUES_YAML, build_settings


def _proposal(*changes: FileChange) -> RemediationProposal:
    return RemediationProposal(
        summary="test",
        changes=list(changes),
        risk="test risk",
        rollback="revert",
    )


def test_valid_values_change_is_accepted(settings: AgentSettings) -> None:
    change = FileChange(
        path="gitops/environments/production/app-values.yaml", content=VALUES_YAML, rationale="x"
    )
    assert validate_proposal(_proposal(change), settings).changes


def test_denied_directories_are_rejected(settings: AgentSettings) -> None:
    for path in (".github/workflows/ci.yml", "security/kyverno/policy.yaml", "scripts/deploy.sh"):
        violations = validate_change_content(path, "kind: ConfigMap\n", settings)
        assert violations, path


def test_path_traversal_rejected(settings: AgentSettings) -> None:
    violations = validate_change_content("../secrets.yaml", "a: b\n", settings)
    assert any("traversal" in v for v in violations)


def test_privileged_container_rejected(settings: AgentSettings) -> None:
    content = "securityContext:\n  privileged: true\n"
    violations = validate_change_content("helm/application/values.yaml", content, settings)
    assert any("privileged" in v for v in violations)


def test_host_network_rejected(settings: AgentSettings) -> None:
    violations = validate_change_content(
        "helm/application/values.yaml", "hostNetwork: true\n", settings
    )
    assert any("hostNetwork" in v for v in violations)


def test_latest_tag_rejected(settings: AgentSettings) -> None:
    content = "image:\n  repository: ghcr.io/x/y\n  tag: latest\n"
    violations = validate_change_content("helm/application/values.yaml", content, settings)
    assert any("latest" in v for v in violations)


def test_secret_material_rejected(settings: AgentSettings) -> None:
    content = "token: ghp_abcdefghijklmnopqrstuvwxyz0123456789\n"
    violations = validate_change_content("helm/application/values.yaml", content, settings)
    assert any("secret" in v for v in violations)


def test_weakening_kyverno_rejected(settings: AgentSettings) -> None:
    content = "validationFailureAction: Audit\n"
    violations = validate_change_content("helm/application/values.yaml", content, settings)
    assert any("Kyverno" in v for v in violations)


def test_invalid_yaml_rejected(settings: AgentSettings) -> None:
    violations = validate_change_content("helm/application/values.yaml", "a: [unclosed\n", settings)
    assert any("invalid YAML" in v for v in violations)


def test_too_many_files_rejected(tmp_path: Path) -> None:
    settings = build_settings(tmp_path, max_files_changed=1)
    changes = [
        FileChange(path="helm/a.yaml", content="a: 1\n", rationale="x"),
        FileChange(path="helm/b.yaml", content="b: 1\n", rationale="x"),
    ]
    with pytest.raises(RemediationValidationError, match="limit"):
        validate_proposal(_proposal(*changes), settings)


def test_empty_proposal_rejected(settings: AgentSettings) -> None:
    with pytest.raises(RemediationValidationError, match="no file changes"):
        validate_proposal(_proposal(), settings)


def test_manual_review_proposal_is_allowed(settings: AgentSettings) -> None:
    proposal = RemediationProposal(
        summary="manual",
        changes=[],
        risk="x",
        rollback="none",
        manual_review_required=True,
    )
    assert validate_proposal(proposal, settings).manual_review_required
