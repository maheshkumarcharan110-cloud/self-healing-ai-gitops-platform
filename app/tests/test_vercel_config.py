"""Vercel deployment configuration and production-behaviour tests.

These tests check the files Vercel reads (``vercel.json``, ``.python-version``,
``pyproject.toml``) and confirm the production settings used by the deployment
serve ``/health`` while leaving docs and metrics disabled.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.main import app as asgi_app
from src.main import create_app

from .conftest import build_settings

APP_ROOT = Path(__file__).resolve().parent.parent


def test_vercel_json_declares_fastapi_and_pinned_install() -> None:
    config = json.loads((APP_ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert config["framework"] == "fastapi"
    assert config["installCommand"] == "pip install --no-cache-dir -r requirements.txt"


def test_python_version_matches_docker_and_ci() -> None:
    pinned = (APP_ROOT / ".python-version").read_text(encoding="utf-8").strip()
    assert pinned == "3.12"


def test_pyproject_declares_vercel_entrypoint() -> None:
    pyproject = tomllib.loads((APP_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["tool"]["vercel"]["entrypoint"] == "src.main:app"
    assert pyproject["project"]["requires-python"] == ">=3.12"


def test_vercel_entrypoint_exports_asgi_app() -> None:
    assert isinstance(asgi_app, FastAPI)


def test_production_settings_serve_health_without_docs_or_metrics() -> None:
    settings = build_settings(
        environment="production",
        demo_mode=False,
        fault_mode="none",
        metrics_enabled=False,
        docs_enabled=False,
    )
    with TestClient(create_app(settings)) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "healthy"}

        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/metrics").status_code == 404
