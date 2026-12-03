"""Recent Git history evidence (read-only subprocess calls)."""

from __future__ import annotations

import logging
import shutil
import subprocess

from src.config import AgentSettings
from src.models import EvidenceItem, Incident

logger = logging.getLogger("agent.collectors.git")


class GitCollector:
    name = "git"

    def __init__(self, settings: AgentSettings) -> None:
        self.settings = settings

    def _git(self, *args: str) -> str:
        git_binary = shutil.which("git")
        if not git_binary:
            raise RuntimeError("git executable not found")
        result = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [git_binary, "-C", self.settings.git_repo_path, *args],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip()[:300] or "git command failed")
        return result.stdout.strip()

    def collect(self, incident: Incident) -> list[EvidenceItem]:
        try:
            log = self._git(
                "log",
                "-n",
                "10",
                "--date=iso",
                "--pretty=format:%h %ad %an %s",
                "--",
                "helm/",
                "gitops/",
            )
            return [
                EvidenceItem(
                    source="git",
                    summary="Recent commits touching deployment configuration",
                    data=log or "no commits found",
                )
            ]
        except (RuntimeError, subprocess.SubprocessError, FileNotFoundError) as exc:
            logger.info("git evidence unavailable", extra={"error": str(exc)})
            return [
                EvidenceItem(
                    source="git",
                    summary="Git history unavailable in agent filesystem",
                    error=str(exc),
                )
            ]
