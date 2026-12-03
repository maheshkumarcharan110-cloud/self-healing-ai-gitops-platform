"""Evidence collection orchestration with redaction."""

from __future__ import annotations

import logging
import time

from src.collectors.base import Collector
from src.diagnosis.redaction import redact_evidence_payload
from src.models import Evidence, EvidenceItem, Incident

logger = logging.getLogger("agent.collectors")


class EvidenceService:
    def __init__(self, collectors: list[Collector]) -> None:
        self.collectors = collectors

    def collect(self, incident: Incident) -> Evidence:
        evidence = Evidence()
        for collector in self.collectors:
            started = time.perf_counter()
            try:
                items = collector.collect(incident)
            except Exception as exc:  # noqa: BLE001 - isolate collector failures
                logger.exception("collector failed", extra={"collector": collector.name})
                items = [
                    EvidenceItem(
                        source=collector.name,
                        summary="Collector failed",
                        error=f"{type(exc).__name__}: {exc}",
                    )
                ]
            for item in items:
                redacted_data, data_count = redact_evidence_payload(item.data)
                redacted_summary, summary_count = redact_evidence_payload(item.summary)
                item.data = redacted_data
                item.summary = str(redacted_summary)
                evidence.redactions += data_count + summary_count
                evidence.add(item)
            logger.info(
                "collector finished",
                extra={
                    "collector": collector.name,
                    "items": len(items),
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
        return evidence
