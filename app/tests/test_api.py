"""API contract and integration tests (in-process, real ASGI stack)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src.config import Settings
from src.main import create_app

from .conftest import build_settings


def test_root_returns_service_metadata(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["service"] == "self-healing-demo-api"
    assert body["status"] == "ok"
    assert body["environment"] == "test"
    assert "/metrics" in body["endpoints"]
    assert "/docs" in body["endpoints"]


def test_root_returns_html_for_browsers() -> None:
    settings = build_settings(
        environment="production",
        metrics_enabled=False,
        docs_enabled=False,
    )
    with TestClient(create_app(settings)) as client:
        response = client.get("/", headers={"Accept": "text/html"})
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert "self-healing-demo-api" in response.text
        assert "/health" in response.text
        assert "/metrics" not in response.text
        assert "/docs" not in response.text


def test_root_html_links_enabled_features(client: TestClient) -> None:
    response = client.get("/", headers={"Accept": "text/html"})
    assert response.status_code == 200
    assert "/metrics" in response.text
    assert "/docs" in response.text


def test_root_json_omits_disabled_endpoints() -> None:
    settings = build_settings(
        environment="production",
        metrics_enabled=False,
        docs_enabled=False,
    )
    with TestClient(create_app(settings)) as client:
        body = client.get("/").json()
        assert body["environment"] == "production"
        assert body["endpoints"] == ["/health", "/ready", "/api/info"]


def test_liveness_and_readiness(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "healthy"}
    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"


def test_application_info_hides_hostname(client: TestClient) -> None:
    response = client.get("/api/info")
    assert response.status_code == 200
    body = response.json()
    assert body["version"] == "1.0.0"
    assert body["environment"] == "test"
    assert "hostname" not in body


def test_metrics_are_exposed_in_prometheus_format(client: TestClient) -> None:
    client.get("/api/info")
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "demo_http_requests_total" in response.text
    assert "demo_http_request_duration_seconds" in response.text


def test_unknown_route_returns_structured_error(client: TestClient) -> None:
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["error"] == "http_error"
    assert "request_id" in body


def test_request_id_is_propagated(client: TestClient) -> None:
    response = client.get("/", headers={"X-Request-ID": "abc123"})
    assert response.headers["X-Request-ID"] == "abc123"


def test_request_id_is_generated(client: TestClient) -> None:
    response = client.get("/")
    assert len(response.headers["X-Request-ID"]) == 32


def test_security_headers_present(client: TestClient) -> None:
    headers = client.get("/").headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert "X-Response-Time-Ms" in headers


def test_readiness_fault_returns_503() -> None:
    settings = build_settings(demo_mode=True, environment="demo", fault_mode="readiness_fail")
    with TestClient(create_app(settings)) as client:
        response = client.get("/ready")
        assert response.status_code == 503
        assert response.json()["status"] == "not_ready"
        assert client.get("/health").status_code == 200


def test_liveness_fault_returns_503() -> None:
    settings = build_settings(demo_mode=True, environment="demo", fault_mode="liveness_fail")
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").status_code == 503
        assert client.get("/ready").status_code == 200


def test_error_5xx_fault_activates_after_threshold() -> None:
    settings = build_settings(
        demo_mode=True,
        environment="demo",
        fault_mode="error_5xx",
        fault_after_requests=2,
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/info").status_code == 200
        # fault_after_requests=2 means the second application request fails
        assert client.get("/api/info").status_code == 500


def test_startup_crash_fault_prevents_startup() -> None:
    settings = build_settings(demo_mode=True, environment="demo", fault_mode="startup_crash")
    try:
        with TestClient(create_app(settings)):
            raise AssertionError("startup should have failed")
    except RuntimeError as exc:
        assert "startup_crash" in str(exc)


def test_faults_are_disabled_in_production() -> None:
    settings = build_settings(demo_mode=True, environment="production", fault_mode="readiness_fail")
    assert Settings(**_settings_kwargs(settings)).fault_enabled is False


def _settings_kwargs(settings: Settings) -> dict:
    return {
        "environment": settings.environment,
        "demo_mode": settings.demo_mode,
        "fault_mode": settings.fault_mode,
    }
