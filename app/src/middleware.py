"""HTTP middleware: correlation IDs, access logs, metrics, security headers."""

from __future__ import annotations

import logging
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from src.logging_config import request_id_var
from src.monitoring.metrics import HTTP_DURATION, HTTP_IN_PROGRESS, HTTP_REQUESTS

logger = logging.getLogger("demo.http")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", "unmatched")


class ObservabilityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        token = request_id_var.set(request_id)
        method = request.method
        HTTP_IN_PROGRESS.labels(method=method).inc()
        started = time.perf_counter()

        try:
            response = await call_next(request)
        except Exception:
            # The exception handler produces the body; this block only records
            # the failure and re-raises so Starlette can render it.
            elapsed = time.perf_counter() - started
            HTTP_REQUESTS.labels(method=method, path=_route_template(request), status="500").inc()
            HTTP_DURATION.labels(method=method, path=_route_template(request)).observe(elapsed)
            HTTP_IN_PROGRESS.labels(method=method).dec()
            logger.exception("request failed", extra={"method": method, "path": request.url.path})
            request_id_var.reset(token)
            raise

        elapsed = time.perf_counter() - started
        path = _route_template(request)
        status = str(response.status_code)
        HTTP_REQUESTS.labels(method=method, path=path, status=status).inc()
        HTTP_DURATION.labels(method=method, path=path).observe(elapsed)
        HTTP_IN_PROGRESS.labels(method=method).dec()

        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time-Ms"] = f"{elapsed * 1000:.2f}"
        for key, value in SECURITY_HEADERS.items():
            response.headers.setdefault(key, value)

        log = logger.info if response.status_code < 500 else logger.error
        log(
            "request completed",
            extra={
                "method": method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round(elapsed * 1000, 2),
                "client": request.client.host if request.client else "-",
            },
        )
        request_id_var.reset(token)
        return response
