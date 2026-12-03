"""Minimal GitHub REST client using the Git data API.

Only the operations needed to open a remediation pull request are implemented.
The client never merges, never force-pushes, and never deletes branches.
"""

from __future__ import annotations

import base64
import logging
from dataclasses import dataclass
from typing import Any, cast

import httpx

from src.models import FileChange

logger = logging.getLogger("agent.github")

API_VERSION = "2022-11-28"


class GitHubAPIError(RuntimeError):
    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        super().__init__(f"GitHub API {status_code}: {message}")


@dataclass
class PullRequestResult:
    number: int
    url: str
    branch: str


class GitHubClient:
    def __init__(
        self,
        token: str,
        repository: str,
        api_url: str = "https://api.github.com",
        timeout: float = 20.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.repository = repository
        self._client = client or httpx.Client(timeout=timeout)
        self._client.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": API_VERSION,
                "User-Agent": "self-healing-ai-agent/1.0",
            }
        )
        self._base = f"{api_url.rstrip('/')}/repos/{repository}"

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        response = self._client.request(method, f"{self._base}{path}", **kwargs)
        if response.status_code >= 400:
            try:
                message = response.json().get("message", "unknown error")
            except ValueError:
                message = response.text[:200]
            raise GitHubAPIError(response.status_code, message)
        if response.status_code == 204:
            return {}
        return cast(dict[str, Any], response.json())

    # ------------------------------------------------------------------ reads
    def get_file(self, path: str, ref: str) -> tuple[str, str] | None:
        try:
            payload = self._request("GET", f"/contents/{path}", params={"ref": ref})
        except GitHubAPIError as exc:
            if exc.status_code == 404:
                return None
            raise
        if payload.get("type") != "file":
            return None
        content = base64.b64decode(payload["content"]).decode("utf-8")
        return content, payload["sha"]

    def get_branch_sha(self, branch: str) -> str:
        payload = self._request("GET", f"/git/ref/heads/{branch}")
        return str(payload["object"]["sha"])

    # ----------------------------------------------------------------- writes
    def create_branch(self, branch: str, sha: str) -> None:
        self._request("POST", "/git/refs", json={"ref": f"refs/heads/{branch}", "sha": sha})

    def commit_changes(
        self,
        branch: str,
        base_branch: str,
        message: str,
        changes: list[FileChange],
    ) -> str:
        base_sha = self.get_branch_sha(base_branch)
        base_commit = self._request("GET", f"/git/commits/{base_sha}")
        base_tree = base_commit["tree"]["sha"]

        tree_entries = []
        for change in changes:
            blob = self._request(
                "POST",
                "/git/blobs",
                json={"content": change.content, "encoding": "utf-8"},
            )
            tree_entries.append(
                {"path": change.path, "mode": "100644", "type": "blob", "sha": blob["sha"]}
            )

        tree = self._request(
            "POST", "/git/trees", json={"base_tree": base_tree, "tree": tree_entries}
        )
        commit = self._request(
            "POST",
            "/git/commits",
            json={"message": message, "tree": tree["sha"], "parents": [base_sha]},
        )
        self.create_branch(branch, commit["sha"])
        logger.info(
            "committed remediation",
            extra={"branch": branch, "sha": commit["sha"], "files": len(changes)},
        )
        return str(commit["sha"])

    def open_pull_request(
        self,
        title: str,
        head: str,
        base: str,
        body: str,
        labels: list[str],
    ) -> PullRequestResult:
        payload = self._request(
            "POST",
            "/pulls",
            json={"title": title, "head": head, "base": base, "body": body, "draft": False},
        )
        number = int(payload["number"])
        try:
            self._request("POST", f"/issues/{number}/labels", json={"labels": labels})
        except GitHubAPIError:
            logger.warning("could not apply PR labels", extra={"pr": number})
        return PullRequestResult(number=number, url=str(payload["html_url"]), branch=head)
