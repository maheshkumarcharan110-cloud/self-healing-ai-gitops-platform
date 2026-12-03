"""Collector contract."""

from __future__ import annotations

from typing import Protocol

from src.models import EvidenceItem, Incident


class Collector(Protocol):
    name: str

    def collect(self, incident: Incident) -> list[EvidenceItem]:  # pragma: no cover - protocol
        ...
