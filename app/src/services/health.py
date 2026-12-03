"""Application metadata and readiness checks."""

from __future__ import annotations

import platform
import socket
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from src.config import Settings


class ApplicationInfo:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.started_at = time.time()

    @property
    def uptime_seconds(self) -> float:
        return round(time.time() - self.started_at, 3)

    def as_dict(self) -> dict[str, Any]:
        return {
            "service": self.settings.name,
            "version": self.settings.version,
            "environment": self.settings.environment,
            "status": "ok",
            "hostname": socket.gethostname(),
            "python_version": platform.python_version(),
            "uptime_seconds": self.uptime_seconds,
            "features": {
                "metrics": self.settings.metrics_enabled,
                "docs": self.settings.docs_enabled,
                "demo_fault_mode": (
                    self.settings.fault_mode if self.settings.demo_mode else "disabled"
                ),
            },
        }


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class ReadinessReport:
    ready: bool
    checks: list[CheckResult] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": "ready" if self.ready else "not_ready",
            "checks": [{"name": c.name, "ok": c.ok, "detail": c.detail} for c in self.checks],
        }


async def evaluate_readiness(settings: Settings, dependency_url: str | None) -> ReadinessReport:
    """Readiness must be cheap: local state plus one optional bounded call."""
    checks = [CheckResult(name="configuration", ok=True, detail="settings loaded")]
    if dependency_url:
        try:
            timeout = settings.dependency_check_timeout_seconds
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.get(dependency_url)
            checks.append(
                CheckResult(
                    name="dependency",
                    ok=response.status_code < 500,
                    detail=f"dependency returned HTTP {response.status_code}",
                )
            )
        except httpx.HTTPError as exc:
            checks.append(CheckResult(name="dependency", ok=False, detail=type(exc).__name__))
    return ReadinessReport(ready=all(c.ok for c in checks), checks=checks)
