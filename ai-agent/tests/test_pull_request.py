"""Pull request manager safety tests."""

from __future__ import annotations

import pytest

from src.config import AgentSettings
from src.github.client import PullRequestResult
from src.github.pull_request import PullRequestManager, slugify
from src.models import FileChange, RemediationProposal
from src.remediation.validator import RemediationValidationError

from .conftest import VALUES_YAML, build_settings, make_incident


def _proposal(path: str = "gitops/environments/production/app-values.yaml") -> RemediationProposal:
    return RemediationProposal(
        summary="fix",
        changes=[FileChange(path=path, content=VALUES_YAML, rationale="x")],
        risk="risk",
        rollback="revert",
    )


class FakeClient:
    def __init__(self) -> None:
        self.committed: tuple | None = None
        self.pr: tuple | None = None

    def commit_changes(self, branch: str, base: str, message: str, changes: list) -> str:
        self.committed = (branch, base, message, changes)
        return "sha"

    def open_pull_request(self, **kwargs: object) -> PullRequestResult:
        self.pr = tuple(kwargs.items())
        return PullRequestResult(
            number=7, url="https://github.com/example/repo/pull/7", branch="ai-fix/x"
        )


def test_slugify() -> None:
    assert slugify("Crash Loop / Bad!") == "crash-loop-bad"
    assert slugify("") == "incident"


def test_dry_run_never_writes(settings: AgentSettings) -> None:
    client = FakeClient()
    manager = PullRequestManager(settings, client=client)  # type: ignore[arg-type]
    assert manager.open(make_incident(), _proposal(), "title", "body") is None
    assert client.committed is None


def test_manual_review_never_writes(tmp_path) -> None:
    settings = build_settings(tmp_path, dry_run=False)
    client = FakeClient()
    manager = PullRequestManager(settings, client=client)  # type: ignore[arg-type]
    proposal = _proposal()
    proposal.manual_review_required = True
    assert manager.open(make_incident(), proposal, "title", "body") is None
    assert client.committed is None


def test_invalid_path_rejected_before_write(tmp_path) -> None:
    settings = build_settings(tmp_path, dry_run=False)
    client = FakeClient()
    manager = PullRequestManager(settings, client=client)  # type: ignore[arg-type]
    with pytest.raises(RemediationValidationError):
        manager.open(make_incident(), _proposal(".github/workflows/ci.yml"), "title", "body")
    assert client.committed is None


def test_successful_pr_creation(tmp_path) -> None:
    settings = build_settings(tmp_path, dry_run=False)
    client = FakeClient()
    manager = PullRequestManager(settings, client=client)  # type: ignore[arg-type]
    result = manager.open(make_incident(), _proposal(), "title", "body")
    assert result is not None
    assert result.number == 7
    assert client.committed is not None
    assert "INC-TEST-0001" in client.committed[2]


def test_missing_token_without_client_fails(tmp_path) -> None:
    settings = build_settings(tmp_path, dry_run=False)
    manager = PullRequestManager(settings)
    with pytest.raises(RuntimeError, match="AGENT_GITHUB_TOKEN"):
        manager.open(make_incident(), _proposal(), "title", "body")
