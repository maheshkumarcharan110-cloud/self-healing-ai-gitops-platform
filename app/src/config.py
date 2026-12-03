"""Environment-driven configuration.

All settings are read from ``APP_``-prefixed environment variables.  No secret
is ever given a default value, and demo fault injection is refused unless the
application is explicitly running in a non-production environment with
``APP_DEMO_MODE=true``.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

VALID_FAULT_MODES = {
    "none",
    "startup_crash",
    "readiness_fail",
    "liveness_fail",
    "error_5xx",
    "memory_leak",
}


class Settings(BaseSettings):
    """Runtime configuration for the demo API."""

    model_config = SettingsConfigDict(
        env_prefix="APP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    name: str = "self-healing-demo-api"
    version: str = "1.0.0"
    environment: str = Field(
        default="development",
        pattern="^(development|test|staging|demo|production)$",
    )
    log_level: str = Field(default="INFO", pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")
    host: str = "0.0.0.0"  # noqa: S104 - bind inside the container namespace
    port: int = Field(default=8000, ge=1, le=65535)

    metrics_enabled: bool = True
    docs_enabled: bool = True

    # Readiness can optionally verify a downstream dependency URL.
    dependency_check_url: str | None = None
    dependency_check_timeout_seconds: float = Field(default=2.0, gt=0, le=10)

    # --- Demo-only fault injection (see docs/incident-response.md) -----------
    demo_mode: bool = False
    fault_mode: str = "none"
    fault_after_requests: int = Field(default=5, ge=1, le=1_000_000)
    memory_leak_mb_per_tick: int = Field(default=8, ge=1, le=256)

    @field_validator("fault_mode")
    @classmethod
    def _validate_fault_mode(cls, value: str) -> str:
        if value not in VALID_FAULT_MODES:
            raise ValueError(f"fault_mode must be one of {sorted(VALID_FAULT_MODES)}")
        return value

    @property
    def fault_enabled(self) -> bool:
        """Fault injection is impossible in production, even if misconfigured."""
        return self.demo_mode and self.environment != "production" and self.fault_mode != "none"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
