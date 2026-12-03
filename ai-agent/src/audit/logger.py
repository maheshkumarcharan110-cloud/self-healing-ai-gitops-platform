"""Append-only JSONL audit trail."""

from __future__ import annotations

import json
import logging
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger("agent.audit")


class AuditLogger:
    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def record(
        self,
        incident_id: str,
        action: str,
        status: str,
        details: dict[str, Any] | None = None,
    ) -> str:
        event = {
            "timestamp": datetime.now(UTC).isoformat(),
            "incident_id": incident_id,
            "action": action,
            "status": status,
            "details": details or {},
        }
        line = json.dumps(event, default=str, separators=(",", ":"))
        with self._lock, self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        logger.info("audit event", extra={"action": action, "status": status})
        return f"{self.path}#{incident_id}:{action}"
