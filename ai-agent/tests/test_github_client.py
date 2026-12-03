"""GitHub REST client tests using httpx MockTransport."""

from __future__ import annotations

import base64
import json
from typing import Any

import httpx
import pytest

from src.github.client import GitHubAPIError, GitHubClient
from src.models import FileChange


def _client(handler: Any) -> GitHubClient:
    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(transport=transport)
    return GitHubClient(
        token="test-token",
        repository="example/repo",
        client=http_client,
    )


def test_get_file_decodes_content() -> None:
    content = "key: value\n"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/contents/helm/values.yaml")
        return httpx.Response(
            200,
            json={
                "type": "file",
                "content": base64.b64encode(content.encode()).decode(),
                "sha": "abc",
            },
        )

    result = _client(handler).get_file("helm/values.yaml", "main")
    assert result == (content, "abc")


def test_get_file_returns_none_on_404() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "Not Found"})

    assert _client(handler).get_file("missing.yaml", "main") is None


def test_commit_changes_uses_git_data_api() -> None:
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        path = request.url.path
        if path.endswith("/git/ref/heads/main"):
            return httpx.Response(200, json={"object": {"sha": "base-sha"}})
        if path.endswith("/git/commits/base-sha"):
            return httpx.Response(200, json={"tree": {"sha": "base-tree"}})
        if path.endswith("/git/blobs"):
            return httpx.Response(201, json={"sha": "blob-sha"})
        if path.endswith("/git/trees"):
            body = json.loads(request.content)
            assert body["base_tree"] == "base-tree"
            assert body["tree"][0]["path"] == "helm/values.yaml"
            return httpx.Response(201, json={"sha": "new-tree"})
        if path.endswith("/git/commits") and request.method == "POST":
            body = json.loads(request.content)
            assert body["parents"] == ["base-sha"]
            return httpx.Response(201, json={"sha": "new-commit"})
        if path.endswith("/git/refs"):
            body = json.loads(request.content)
            assert body["ref"] == "refs/heads/ai-fix/test"
            return httpx.Response(201, json={})
        raise AssertionError(f"unexpected call {request.method} {path}")

    client = _client(handler)
    sha = client.commit_changes(
        "ai-fix/test",
        "main",
        "fix",
        [FileChange(path="helm/values.yaml", content="a: 1\n", rationale="x")],
    )
    assert sha == "new-commit"
    assert any("git/blobs" in path for _, path in calls)


def test_open_pull_request_returns_result() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/pulls"):
            return httpx.Response(
                201, json={"number": 42, "html_url": "https://github.com/example/repo/pull/42"}
            )
        if request.url.path.endswith("/issues/42/labels"):
            return httpx.Response(200, json=[])
        raise AssertionError(request.url.path)

    result = _client(handler).open_pull_request(
        "title", "ai-fix/test", "main", "body", ["ai-remediation"]
    )
    assert result.number == 42
    assert result.url.endswith("/pull/42")


def test_api_errors_are_wrapped() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"message": "forbidden"})

    with pytest.raises(GitHubAPIError) as exc:
        _client(handler).get_branch_sha("main")
    assert exc.value.status_code == 403
