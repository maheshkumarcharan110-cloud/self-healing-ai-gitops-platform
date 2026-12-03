"""Shared test fixtures."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.config import Settings
from src.main import create_app


def build_settings(**overrides: object) -> Settings:
    base = {
        "environment": "test",
        "demo_mode": False,
        "fault_mode": "none",
        "metrics_enabled": True,
        "docs_enabled": True,
        "log_level": "WARNING",
    }
    base.update(overrides)
    return Settings(**base)


@pytest.fixture
def client() -> TestClient:
    with TestClient(create_app(build_settings())) as test_client:
        yield test_client
