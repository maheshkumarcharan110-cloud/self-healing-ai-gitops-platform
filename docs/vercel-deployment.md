# Vercel Deployment (FastAPI API only)

This document describes the optional Vercel hosting path for the demo FastAPI
service. Vercel is **not** a replacement for the Kubernetes/GitOps platform: it
hosts only the stateless public API. The agent, Prometheus, Grafana,
Alertmanager, ArgoCD, and every Kubernetes component stay in the cluster.

> **Status:** deployed on the free Vercel Hobby plan and verified on
> 2026-12-03. Production URL:
> <https://self-healing-ai-gitops-platform.vercel.app>. Health endpoint:
> <https://self-healing-ai-gitops-platform.vercel.app/health>.
>
> PR #8 was approved, merged as `d41e4b3`, and Vercel now builds production
> deployments from `main` through the GitHub integration. The first Git-driven
> production deployment (`dpl_BrjkYZxZhpPd8AmdUdeu3JFYA5bG`) was verified after
> the merge. The earlier CLI deployment was used only for the initial bring-up.

## Deployed project

| Setting | Value |
| --- | --- |
| Project | `self-healing-ai-gitops-platform` |
| Vercel scope | `cyber-c03f` (team Cyber, Hobby plan) |
| Framework preset | FastAPI |
| Root Directory | `app` |
| Install Command | `pip install --no-cache-dir -r requirements.txt` |
| Python runtime | `3.12.16` (from `.python-version`) |
| Production branch | `main` |
| Git repository | `maheshkumarcharan110-cloud/self-healing-ai-gitops-platform` |
| Production URL | <https://self-healing-ai-gitops-platform.vercel.app> |
| First Git-driven source | `main` at merge commit `d41e4b3baee7c9d9ecc5aafe6a22b10fb9177bb6` |
| First Git-driven deployment ID | `dpl_BrjkYZxZhpPd8AmdUdeu3JFYA5bG` |
| First Git-driven deployment URL | <https://self-healing-ai-gitops-platform-lt0j7ezbm-cyber-c03f.vercel.app> |
| First Git-driven build duration | 14 seconds |
| Cost | $0; no paid add-ons, domains, or DNS changes |

The deployment ID and URL above are historical: they identify the first
Git-driven production deployment. The current production deployment changes on
every push to `main`; use the production URL or `vercel ls` to find the live one.

## What runs where

| Component | Vercel | Kubernetes / VPS |
| --- | --- | --- |
| FastAPI demo API (`/`, `/health`, `/ready`, `/api/info`) | Yes (optional) | Yes (canonical deployment) |
| `/metrics` Prometheus endpoint | Route exists but disabled by default | Enabled and scraped by Prometheus |
| AI incident agent | No | Yes (long-running deployment) |
| Prometheus, Alertmanager, Grafana | No | Yes |
| ArgoCD, Kyverno, cert-manager | No | Yes |
| Docker images in GHCR | No | Pulled by Kubernetes |

Vercel Functions are request-scoped and stateless. They cannot run a permanent
Uvicorn process, a Docker daemon, a Kubernetes control plane, or a continuously
running agent. Anything that needs durable state or a background loop stays off
Vercel.

## Files

| File | Purpose |
| --- | --- |
| `app/vercel.json` | Selects the FastAPI framework preset and installs the pinned `requirements.txt` with pip. |
| `app/.python-version` | Pins Python `3.12`, matching `app/Dockerfile` and CI. |
| `app/.vercelignore` | Keeps the virtualenv, caches, tests, and dev requirements out of the upload. |
| `app/pyproject.toml` | Declares `[tool.vercel] entrypoint = "src.main:app"` and `requires-python = ">=3.12"`. |
| `app/tests/test_vercel_config.py` | Validates the config, entrypoint, and production behaviour. |

No adapter module is needed. Vercel's FastAPI preset detects the `app` object in
`src/main.py`; the explicit `tool.vercel.entrypoint` makes that contract stable.
The application factory, middleware, structured logging, request IDs, exception
handlers, and routes are unchanged.

## Runtime and dependency compatibility

- Python 3.12 is supported by Vercel and matches Docker/CI.
- Runtime dependencies come from the pinned `app/requirements.txt`
  (`fastapi`, `starlette`, `pydantic`, `pydantic-settings`,
  `prometheus-client`, `httpx`, `uvicorn`, and transitive pins).
- Every dependency is pure Python or ships manylinux wheels; no system library
  or compiler is required.
- Startup performs no persistent filesystem writes. Metrics, fault counters, and
  `ApplicationInfo` uptime are per-instance and intentionally not durable.
- `prometheus_client` keeps metrics in process memory. On Vercel that data is
  per-function-instance and is not a replacement for cluster Prometheus.

## Vercel project settings

When importing the GitHub repository in the Vercel dashboard:

| Setting | Value |
| --- | --- |
| Framework Preset | `FastAPI` |
| Root Directory | `app` |
| Install Command | `pip install --no-cache-dir -r requirements.txt` |
| Build Command | leave empty (Vercel detects the Python build) |
| Output Directory | leave empty |
| Python Version | `3.12` (from `.python-version` / `requires-python`) |

`app/vercel.json` already encodes the framework and install command, so the
dashboard values should match rather than override them.

## Environment variables

Set these in **Vercel → Project → Settings → Environment Variables** for the
Production environment. No secret is required for the API.

| Variable | Production value | Default if unset | Notes |
| --- | --- | --- | --- |
| `APP_ENVIRONMENT` | `production` | `development` | Also disables demo faults. |
| `APP_LOG_LEVEL` | `INFO` | `INFO` | Structured JSON logs to Vercel logs. |
| `APP_METRICS_ENABLED` | `false` | `true` | Keeps `/metrics` from being public; Prometheus scrapes Kubernetes instead. |
| `APP_DOCS_ENABLED` | `false` | `true` | Disables `/docs` and `/openapi.json` in production. |
| `APP_DEMO_MODE` | `false` | `false` | Fault injection is refused in production regardless. |
| `APP_FAULT_MODE` | `none` | `none` | Never enable faults on the public deployment. |
| `APP_DEPENDENCY_CHECK_URL` | unset/empty | unset | Optional downstream readiness check. |
| `APP_HOST`, `APP_PORT` | not needed | `0.0.0.0:8000` | Vercel supplies its own listener. |

Do not add GitHub tokens, kubeconfigs, LLM keys, or agent secrets to the Vercel
project. The API does not read them. Never commit or paste secret values.

The metrics and docs routes still exist in code. With the variables above they
return `404`; enabling them would expose operational detail publicly, so keep
them disabled on Vercel.

## Local development (unchanged)

```bash
cd app
.venv/bin/uvicorn src.main:app --reload --port 8000
curl -s localhost:8000/health
curl -s localhost:8000/api/info
```

Docker and Kubernetes workflows are untouched:

```bash
docker build -t self-healing-app:local app
```

## Deploy with the Vercel CLI

Prerequisites: Node.js with npm, a Vercel account, and authorization to create a
project. Installing the CLI and logging in are user actions; never bypass them.

```bash
# 1. Install Node.js from https://nodejs.org/ if `node`/`npm` are missing.
node --version
npm --version

# 2. Install the official CLI (version 48.1.8 or newer is required for the
#    current FastAPI preset).
npm install -g vercel
vercel --version

# 3. Authenticate interactively. This uses Vercel's device flow and stores a
#    local CLI token; never paste the token into chat or commit it.
vercel login

# 4. Link the repository root to the project. The project's Root Directory is
#    `app`, so deploy from the repository root, not from `app/`.
cd /path/to/self-healing-ai-gitops-platform
vercel link --yes --project self-healing-ai-gitops-platform
vercel --prod
```

If you deploy from `app/` while the project Root Directory is also `app`,
Vercel looks for `app/app` and fails with
`The specified Root Directory "app" does not exist`. Either deploy from the
repository root (current setup) or set Root Directory to `.` if you deliberately
want to deploy only the `app/` directory.

Alternatively, use the Vercel dashboard's GitHub integration. This project is
already connected to
`maheshkumarcharan110-cloud/self-healing-ai-gitops-platform` with Production
Branch `main`, Root Directory `app`, and the FastAPI preset. Pushes to `main`
deploy automatically; PR branches create preview deployments.

The first `vercel --prod` prints the deployment URL. That printed URL is the only
source of truth; do not guess or reuse an example URL.

## Verify the deployment

Verified on 2026-12-03 against the production alias:

```bash
export VERCEL_URL="https://self-healing-ai-gitops-platform.vercel.app"

curl -i "$VERCEL_URL/health"
# HTTP/2 200
# {"status":"healthy"}

curl -i "$VERCEL_URL/"
# API clients: HTTP 200 JSON metadata. The endpoints list reflects enabled
# features only (no /metrics or /docs when they are disabled).

curl -i -H 'Accept: text/html' "$VERCEL_URL/"
# Browsers: HTTP 200 text/html landing page with links to enabled endpoints.

curl -i "$VERCEL_URL/api/info"
# HTTP/2 200
# {"service":"self-healing-demo-api","version":"1.0.0",
#  "environment":"production","status":"ok","python_version":"3.12.16",
#  "features":{"metrics":false,"docs":false,"demo_fault_mode":"disabled"}}

curl -i "$VERCEL_URL/docs"        # 404 (docs disabled)
curl -i "$VERCEL_URL/metrics"     # 404 (metrics disabled)
```

The response also includes HSTS (`strict-transport-security`) and the
application's security headers (`x-content-type-options`, `x-frame-options`,
`referrer-policy`, `permissions-policy`, `cross-origin-opener-policy`) plus
`x-request-id` and `x-response-time-ms`.

Check build and runtime logs:

```bash
vercel logs --deployment self-healing-ai-gitops-platform.vercel.app
```

The production logs showed `application starting` with
`environment=production` and `fault_mode=disabled`, structured JSON request
records for `/health`, `/api/info`, `/docs`, and `/metrics`, and no import,
dependency, or startup errors.

## Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `Root Directory "app" does not exist` | Deployed from `app/` while Root Directory is also `app` | Deploy from the repository root, or set Root Directory to `.` if deploying only `app/`. |
| Build fails resolving dependencies | Vercel used `pyproject.toml` ranges instead of the pins | Confirm `app/vercel.json` `installCommand` is present and Root Directory is `app`. |
| `No entrypoint found` | Wrong Root Directory or entrypoint | Set Root Directory to `app`; confirm `[tool.vercel] entrypoint = "src.main:app"`. |
| `ModuleNotFoundError: src` | Deployed from the repository root | Root Directory must be `app`, not the repository root. |
| `/health` returns 500 | Startup import/config error | Read `vercel logs`; validate `APP_*` values against `app/src/config.py`. |
| `/metrics` returns 404 | Expected in production | `APP_METRICS_ENABLED=false`; scrape the Kubernetes deployment instead. |
| Python version mismatch | Unsupported or missing pin | Keep `app/.python-version` at `3.12` and `requires-python = ">=3.12"`. |
| Wrong URL tested | Preview vs production | Use the URL printed by `vercel --prod`. |

## Free-plan limits

This deployment uses the **Hobby plan only**. No Pro/Enterprise upgrade, paid
add-on, domain purchase, or DNS change was made. Monitor the project's usage in
the Vercel dashboard and keep these constraints in mind:

- Hobby includes a monthly allowance for function invocations, bandwidth, and
  build minutes. Check the current limits and usage in the dashboard; do not
  assume a feature is free.
- Commercial use may require a paid plan under Vercel's terms. This project is a
  personal portfolio/demo deployment.
- Serverless functions have execution-duration and payload limits; the API is
  intentionally small and stateless.
- Preview deployments may be protected by Vercel Authentication. The production
  alias is the public endpoint verified above.
- If usage approaches a limit, reduce traffic or disable the Vercel host; the
  Kubernetes platform is unaffected.

## Limitations

- No persistent process, disk, or shared memory. Uptime and counters reset per
  instance; fault injection is disabled.
- No background workers, schedulers, or agent loop.
- No Docker, Kubernetes API, Prometheus, Grafana, or ArgoCD on Vercel.
- Serverless cold starts add latency compared with the always-on Kubernetes pods.
- Vercel is an additional public API host, not the production source of truth.
  The cluster remains the canonical runtime for the full platform.

## Rollback

Remove the Vercel project or redeploy a previous deployment from the Vercel
dashboard. No Kubernetes, GitOps, DNS, or GHCR state is affected because Vercel
does not own any of it.
