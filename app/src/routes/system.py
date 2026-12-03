"""System, health, info, and metrics routes."""

from __future__ import annotations

import html
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from src.config import Settings
from src.monitoring.metrics import DEMO_FAULTS_ACTIVE, READINESS
from src.services.faults import FaultInjector
from src.services.health import ApplicationInfo, evaluate_readiness

router = APIRouter()


def get_app_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def get_info(request: Request) -> ApplicationInfo:
    return cast(ApplicationInfo, request.app.state.info)


def get_faults(request: Request) -> FaultInjector:
    return cast(FaultInjector, request.app.state.faults)


_LANDING_CSS = """
:root {
  color-scheme: dark;
  --bg: #0b1120;
  --panel: #111a2e;
  --line: #1f2a44;
  --text: #e6edf7;
  --muted: #94a3b8;
  --accent: #38bdf8;
  --ok: #34d399;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  min-height: 100vh;
  background: radial-gradient(1200px 600px at 20% -10%, #12304a 0%, var(--bg) 55%);
  color: var(--text);
  font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
}
main { width: min(960px, 92vw); margin: 0 auto; padding: 64px 0; }
.badge {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 6px 12px;
  border: 1px solid rgba(52, 211, 153, 0.35);
  border-radius: 999px;
  color: var(--ok);
  background: rgba(52, 211, 153, 0.08);
  font-size: 13px;
  font-weight: 600;
  letter-spacing: 0.02em;
}
.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--ok);
  box-shadow: 0 0 12px var(--ok);
}
h1 {
  margin: 18px 0 8px;
  font-size: clamp(34px, 6vw, 56px);
  line-height: 1.05;
  letter-spacing: -0.03em;
}
.sub { margin: 0; color: var(--muted); font-size: 16px; }
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 14px;
  margin: 36px 0;
}
.card {
  display: block;
  padding: 18px;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.03), transparent), var(--panel);
  color: inherit;
  text-decoration: none;
  transition: border-color 0.15s, transform 0.15s;
}
.card:hover { border-color: var(--accent); transform: translateY(-2px); }
.card h2 { margin: 0 0 6px; font-size: 16px; }
.card p { margin: 0 0 14px; color: var(--muted); font-size: 14px; }
code { color: var(--accent); font-size: 13px; }
.note {
  padding: 22px;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: var(--panel);
}
.note h2 { margin: 0 0 10px; font-size: 16px; }
.note p { margin: 8px 0; color: var(--muted); line-height: 1.6; font-size: 14px; }
a { color: var(--accent); }
footer { margin-top: 28px; color: var(--muted); font-size: 13px; }
"""


def _enabled_endpoints(settings: Settings) -> list[str]:
    """Return only the endpoints that are actually available in this environment."""
    endpoints = ["/health", "/ready", "/api/info"]
    if settings.metrics_enabled:
        endpoints.append("/metrics")
    if settings.docs_enabled:
        endpoints.append("/docs")
    return endpoints


def _landing_page(settings: Settings, info: ApplicationInfo) -> str:
    name = html.escape(settings.name)
    version = html.escape(settings.version)
    environment = html.escape(settings.environment)
    repo_url = (
        "https://github.com/maheshkumarcharan110-cloud/"
        "self-healing-ai-gitops-platform"
    )

    cards = [
        ("Health", "/health", "Liveness probe"),
        ("Readiness", "/ready", "Dependency and readiness check"),
        ("Application info", "/api/info", "Version, environment, and features"),
    ]
    if settings.metrics_enabled:
        cards.append(("Prometheus metrics", "/metrics", "Prometheus exposition format"))
    if settings.docs_enabled:
        cards.append(("API docs", "/docs", "Interactive OpenAPI documentation"))

    card_html = "".join(
        f'<a class="card" href="{html.escape(path)}"><h2>{html.escape(label)}</h2>'
        f"<p>{html.escape(description)}</p><code>{html.escape(path)}</code></a>"
        for label, path, description in cards
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} · API</title>
<style>{_LANDING_CSS}</style>
</head>
<body>
<main>
<header>
<span class="badge"><span class="dot"></span>API online</span>
<h1>{name}</h1>
<p class="sub">Version {version} · {environment}</p>
</header>
<section class="grid">{card_html}</section>
<section class="note">
<h2>About this deployment</h2>
<p>This Vercel host runs only the stateless FastAPI API. The AI incident agent,
Kubernetes, ArgoCD, Prometheus, Grafana, and Alertmanager run outside Vercel.</p>
<p>Uptime: {info.uptime_seconds}s. This value is per serverless instance and
resets when Vercel recycles the function.</p>
<p><a href="{repo_url}">Source on GitHub</a></p>
</section>
<footer>Self-Healing AI GitOps Platform · public API</footer>
</main>
</body>
</html>"""


@router.get("/", tags=["system"], summary="Service landing page")
async def root(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    info: Annotated[ApplicationInfo, Depends(get_info)],
) -> Response:
    """Serve a browser-friendly HTML page, or JSON for API clients."""
    if "text/html" in request.headers.get("accept", "").lower():
        return HTMLResponse(_landing_page(settings, info))
    return JSONResponse(
        {
            "service": settings.name,
            "version": settings.version,
            "environment": settings.environment,
            "status": "ok",
            "uptime_seconds": info.uptime_seconds,
            "endpoints": _enabled_endpoints(settings),
        }
    )


@router.get("/health", tags=["health"], summary="Liveness probe")
async def health(faults: Annotated[FaultInjector, Depends(get_faults)]) -> Response:
    if not faults.liveness_ok():
        return Response(
            content='{"status":"unhealthy","reason":"liveness fault"}',
            media_type="application/json",
            status_code=503,
        )
    return Response(content='{"status":"healthy"}', media_type="application/json")


@router.get("/ready", tags=["health"], summary="Readiness probe")
async def ready(
    settings: Annotated[Settings, Depends(get_app_settings)],
    faults: Annotated[FaultInjector, Depends(get_faults)],
) -> Response:
    if not faults.readiness_ok():
        READINESS.set(0)
        return Response(
            content='{"status":"not_ready","checks":[{"name":"demo_fault","ok":false}]}',
            media_type="application/json",
            status_code=503,
        )
    report = await evaluate_readiness(settings, settings.dependency_check_url)
    READINESS.set(1 if report.ready else 0)
    import json

    return Response(
        content=json.dumps(report.as_dict()),
        media_type="application/json",
        status_code=200 if report.ready else 503,
    )


@router.get("/api/info", tags=["system"], summary="Application information")
async def api_info(
    settings: Annotated[Settings, Depends(get_app_settings)],
    info: Annotated[ApplicationInfo, Depends(get_info)],
    faults: Annotated[FaultInjector, Depends(get_faults)],
) -> dict[str, Any]:
    faults.record_application_request()
    if faults.should_fail_error_5xx():
        raise HTTPException(status_code=500, detail="Internal server error")
    payload = info.as_dict()
    payload.pop("hostname", None)  # avoid leaking infrastructure details publicly
    return payload


@router.get(
    "/metrics",
    tags=["observability"],
    summary="Prometheus metrics",
    include_in_schema=False,
)
async def metrics(
    settings: Annotated[Settings, Depends(get_app_settings)],
    faults: Annotated[FaultInjector, Depends(get_faults)],
) -> Response:
    if not settings.metrics_enabled:
        raise HTTPException(status_code=404, detail="Metrics disabled")
    if faults.active:
        DEMO_FAULTS_ACTIVE.labels(mode=faults.mode).set(1)
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
