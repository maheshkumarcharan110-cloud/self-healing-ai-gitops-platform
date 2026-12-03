"""Configuration validation tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.config import Settings
from src.services.faults import FaultInjector


def test_invalid_fault_mode_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(fault_mode="rm-rf")


def test_invalid_environment_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(environment="prod")


def test_production_never_enables_faults() -> None:
    settings = Settings(environment="production", demo_mode=True, fault_mode="readiness_fail")
    assert settings.fault_enabled is False
    assert FaultInjector(settings).readiness_ok() is True


def test_demo_fault_requires_demo_mode() -> None:
    settings = Settings(environment="demo", demo_mode=False, fault_mode="readiness_fail")
    assert settings.fault_enabled is False


def test_fault_after_requests_lower_bound() -> None:
    with pytest.raises(ValidationError):
        Settings(fault_after_requests=0)
