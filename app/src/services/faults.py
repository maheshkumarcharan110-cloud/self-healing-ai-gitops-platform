"""Controlled, demo-only fault injection.

Faults are **never** active in production.  They exist so incident-response
scenarios can be reproduced without hand-editing live workloads.
"""

from __future__ import annotations

import logging
import threading
import time

from src.config import Settings

logger = logging.getLogger("demo.faults")


class FaultInjector:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = threading.Lock()
        self._application_requests = 0
        self._started = False

    # ------------------------------------------------------------------ state
    @property
    def mode(self) -> str:
        return self.settings.fault_mode if self.settings.fault_enabled else "none"

    @property
    def active(self) -> bool:
        return self.settings.fault_enabled

    def record_application_request(self) -> None:
        with self._lock:
            self._application_requests += 1

    def should_fail_error_5xx(self) -> bool:
        if self.mode != "error_5xx":
            return False
        with self._lock:
            return self._application_requests >= self.settings.fault_after_requests

    # --------------------------------------------------------------- lifecycle
    def on_startup(self) -> None:
        if self.mode == "startup_crash":
            logger.error("demo fault injected: startup_crash", extra={"fault_mode": self.mode})
            raise RuntimeError("Demo fault: intentional startup failure (startup_crash)")

        if self.mode == "memory_leak" and not self._started:
            self._started = True
            threading.Thread(
                target=self._leak_memory, name="demo-memory-leak", daemon=True
            ).start()
            logger.warning(
                "demo fault injected: memory_leak",
                extra={"mb_per_tick": self.settings.memory_leak_mb_per_tick},
            )

        if self.active:
            logger.warning("demo fault mode active", extra={"fault_mode": self.mode})

    def _leak_memory(self) -> None:
        retained: list[bytearray] = []
        chunk = self.settings.memory_leak_mb_per_tick * 1024 * 1024
        while True:
            retained.append(bytearray(chunk))
            time.sleep(2)

    # --------------------------------------------------------------- endpoints
    def readiness_ok(self) -> bool:
        return self.mode != "readiness_fail"

    def liveness_ok(self) -> bool:
        return self.mode != "liveness_fail"
