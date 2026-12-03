# syntax=docker/dockerfile:1.7
ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim-bookworm AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /build
COPY requirements.txt ./
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:${PYTHON_VERSION}-slim-bookworm AS runtime

LABEL org.opencontainers.image.title="self-healing-ai-agent" \
      org.opencontainers.image.description="AI incident triage and human-reviewed remediation agent" \
      org.opencontainers.image.source="https://github.com/maheshkumarcharan110-cloud/self-healing-ai-gitops-platform" \
      org.opencontainers.image.licenses="MIT"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:${PATH}" \
    AGENT_ENVIRONMENT=production \
    AGENT_DRY_RUN=true

RUN groupadd --gid 10001 agent \
    && useradd --uid 10001 --gid agent --home-dir /home/agent --create-home --shell /usr/sbin/nologin agent \
    && mkdir -p /app /app/audit /app/incidents \
    && chown -R agent:agent /app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=agent:agent src /app/src

WORKDIR /app
USER 10001:10001

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2).read()"]

ENTRYPOINT ["uvicorn", "src.api.server:app"]
CMD ["--host", "0.0.0.0", "--port", "8080", "--no-access-log", "--proxy-headers"]
