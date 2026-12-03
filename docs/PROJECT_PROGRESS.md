# Project Progress

Last updated: 2026-12-03 (local development environment)

This file is the single source of truth for what is done, what is verified, and
what is blocked. Do not mark an item complete until it has been executed and the
result recorded here.

## Status legend

- **DONE** - implemented and verified locally.
- **IMPLEMENTED** - written but not yet executed (for example, needs a cluster).
- **BLOCKED** - waiting on an external dependency or user action.
- **DEFERRED** - intentionally out of scope for the current phase.

## Phase status

| Phase | Scope | Status | Evidence / blocker |
| --- | --- | --- | --- |
| 1 | Environment discovery | DONE | Ubuntu 26.04.1 LTS, 4 vCPU, 7.1 GiB RAM, Python 3.14.4, no Docker, no passwordless sudo. |
| 2 | FastAPI demo application | DONE | 26 tests pass, 91% coverage, ruff and strict mypy clean. |
| 3 | AI incident agent | DONE | 86 tests pass, 76% coverage, ruff and strict mypy clean. |
| 4 | Helm charts and Kubernetes policy | DONE | Both charts lint; 16 rendered resources validate with kubeconform; 14/14 Kyverno tests pass against 8 CEL `ValidatingPolicy` resources. |
| 5 | GitOps with ArgoCD | IMPLEMENTED | App-of-apps, child Applications, ArgoCD/Kyverno/cert-manager values, ClusterIssuers, and bootstrap scripts are written. Not yet applied to a cluster. |
| 6 | CI/CD and supply chain | DONE | `v1.0.0` published both images to GHCR with SPDX SBOM and SLSA provenance. Digest-pin PR #7 merged as `224ad6b` after green CI. |
| 7 | Security hardening and scanning | DONE (local) | Trivy config/secret clean, hadolint clean, Checkov 0 failures, gitleaks no leaks. Local Docker build/run remains **BLOCKED** (Docker absent); CI image builds succeeded. |
| 8 | Documentation | DONE | README and `docs/` cover architecture, install, deploy, security, incidents, operations, cost, backup, and maintenance. |
| 9 | Local integration validation | BLOCKED | Docker is not installed and sudo requires a password, so images cannot be built or run locally. |
| 10 | Cloud deployment | BLOCKED | Needs the real domain, Hetzner/Cloudflare authorization, and explicit approval for paid infrastructure. |
| 11 | Live self-healing scenarios | BLOCKED | Requires a deployed cluster and published images. |
| 12 | Vercel API hosting (optional) | DONE | Free Hobby deployment at <https://self-healing-ai-gitops-platform.vercel.app>; `/health` 200, `/api/info` 200, docs/metrics 404, Python 3.12.16, logs clean. PR #8 remains open. |

## Verified locally

Commands were run from the repository root on 2026-12-03. The initial commit
contains the full implementation and the working tree was clean after all gates
passed.

| Check | Result |
| --- | --- |
| `cd app && pytest --cov=src` | 26 passed, 91% coverage |
| `cd app && ruff check .` | clean |
| `cd app && mypy src` | clean (strict) |
| `cd ai-agent && pytest --cov=src` | 86 passed, 76% coverage |
| `cd ai-agent && ruff check .` | clean |
| `cd ai-agent && mypy src` | clean (strict) |
| `helm lint helm/application` | pass |
| `helm lint helm/ai-agent` | pass |
| `helm template` (both charts) | 16 resources total: app 7, agent 9 |
| `kubeconform -strict` (rendered) | 14 valid, 2 skipped (ServiceMonitor CRD schema not bundled) |
| `kyverno test security/kyverno/tests` | 14/14 passed, 8 policies / 7 resources |
| `trivy config --config security/trivy/trivy.yaml .` | 0 HIGH/CRITICAL findings |
| `trivy fs --scanners secret` | no secrets found |
| `hadolint app/Dockerfile ai-agent/Dockerfile` | clean |
| `checkov --config-file security/checkov/.checkov.yaml` | 0 failed checks (dockerfile, kubernetes, helm) |
| `gitleaks dir . --config .gitleaks.toml` | no leaks found |
| `actionlint` | clean |
| GitHub Actions CI (run `47072148394`) | 7/7 jobs passed: app, agent, manifests/Kyverno, security, secret scan, actionlint, container build |
| Publish `v1.0.0` (run `47075309149`) | success: both images pushed, digest-pin PR #7 opened |
| Digest-pin CI (run `47076044508`) | 7/7 jobs passed after manually reopening the bot-created PR |

## Release v1.0.0

Tag `v1.0.0` is annotated, points at `71324ce`, and was pushed to GitHub on
2026-12-03. The publish workflow ran successfully at
<https://github.com/maheshkumarcharan110-cloud/self-healing-ai-gitops-platform/actions/runs/47075309149>.

| Artifact | Published value |
| --- | --- |
| App tags | `1.0.0`, `1.0`, `sha-71324ce` |
| Agent tags | `1.0.0`, `1.0`, `sha-71324ce` |
| App index digest | `sha256:b910d914f83a61ab53db05a7a24169c8f5ab1d2c913c2ab4f3ad8b4eb8ad692b` |
| Agent index digest | `sha256:7ab4ad2a1ee0b7c4e13d35235e8022d8d06177f79827ed4adced8ababe10999a` |
| App platform digest | `sha256:60ffe6692e9962bcf5f7f4962d9670d5cdf5315f2a185faed2dcca3350681c62` |
| Agent platform digest | `sha256:63d77046274e5b8f4e60c8f2ffc64e7c14bfd1d414cf503d13915b0f57a6ae89` |
| App SBOM | SPDX-2.3, 160 packages, attestation layer verified in GHCR |
| Agent SBOM | SPDX-2.3, 182 packages, attestation layer verified in GHCR |
| Provenance | SLSA v1 for both images, build type `moby/buildkit`, commit `sha-71324ce` |
| Registry access | Anonymous pull succeeded for both `1.0.0` manifests, so packages are public |

The digest-pin PR is #7 on `chore/publish-1.0.0`. Its diff changes only the two
production values files, and the pinned digests match the registry index digests
above. CI passed 7/7. It was approved and merged as commit `224ad6b` on
2026-12-03, so `main` now pins both images by digest.

## Optional Vercel API hosting

Vercel can host only the stateless FastAPI API as an additional public endpoint.
Kubernetes remains the canonical runtime, and the agent, ArgoCD, Kyverno,
cert-manager, Prometheus, Alertmanager, and Grafana stay in the cluster.

| Item | Status | Evidence |
| --- | --- | --- |
| Vercel configuration | DONE (local) | `app/vercel.json`, `app/.python-version` (3.12), `app/.vercelignore`, `[tool.vercel] entrypoint = "src.main:app"`. |
| Config and production-route tests | DONE (local) | 5 tests cover JSON validity, Python pin, entrypoint import, and production `/health` with `/docs` and `/metrics` returning 404. |
| Documentation | DONE | [vercel-deployment.md](vercel-deployment.md), README, architecture, and this file. |
| Branch and PR | DONE | Branch `feature/vercel-deployment`, PR #8; 7/7 CI jobs green plus a passing Vercel preview deployment. Not merged pending explicit approval. |
| Production deployment | DONE | Project `self-healing-ai-gitops-platform` in scope `cyber-c03f` (Hobby), deployment `dpl_DJxwFrBqNKboXPi4SBki2X4X3cYT`, build 25s. |
| Public URL and `/health` verification | DONE | <https://self-healing-ai-gitops-platform.vercel.app/health> returns HTTP 200 `{"status":"healthy"}` over HTTPS. |

Vercel environment variables (no secrets required): `APP_ENVIRONMENT=production`,
`APP_LOG_LEVEL=INFO`, `APP_METRICS_ENABLED=false`, `APP_DOCS_ENABLED=false`,
`APP_DEMO_MODE=false`, `APP_FAULT_MODE=none`.

### Verified Vercel deployment

Verified on 2026-12-03 against
<https://self-healing-ai-gitops-platform.vercel.app>:

| Check | Result |
| --- | --- |
| `GET /` (browser) | HTTP 200 `text/html` landing page; links only enabled endpoints |
| `GET /` (API client) | HTTP 200 JSON; endpoint list excludes disabled `/metrics` and `/docs` |
| `GET /health` | HTTP 200, `{"status":"healthy"}`, HSTS and security headers present |
| `GET /api/info` | HTTP 200, `environment=production`, Python `3.12.16`, `metrics=false`, `docs=false`, fault mode disabled |
| `GET /docs` | HTTP 404 (disabled in production) |
| `GET /metrics` | HTTP 404 (disabled in production) |
| Runtime logs | Structured JSON, request IDs, `application starting` with production/disabled faults, no import or startup errors |
| Build | Ready in 25s on the basic build machine; 5.84 MiB cache, ~1,409 files |
| Git integration | Connected to `maheshkumarcharan110-cloud/self-healing-ai-gitops-platform`, Production Branch `main`; preview deployment passed on PR #8 |
| Plan / cost | Hobby plan; no paid add-ons, domain purchase, or DNS change |

The initial production deployment was created from the
`feature/vercel-deployment` working tree with the Vercel CLI. The Git connection
means future pushes to `main` deploy automatically. PR #8 is still open and must
be reviewed and merged by the user before that path is canonical.

## Blocked items

### BLOCKED: Docker image build and run

Docker is not installed and the account has no passwordless sudo. The local
Dockerfiles, hadolint checks, and CI build job are ready. To unblock, either:

```bash
sudo apt-get install -y docker.io
sudo usermod -aG docker "$USER"
# log out and back in
```

or provide Docker/Podman access another way. Then run:

```bash
docker build -t self-healing-app:test app
docker build -t self-healing-agent:test ai-agent
```

### BLOCKED: Cloud deployment

The following are unknown or not authorized:

- The real domain name. Code uses `app.example.invalid` and
  `DOMAIN_NAME_PLACEHOLDER`.
- Hetzner API/project access and approval to create a paid server.
- Cloudflare API access for DNS.
- A decision to enable the public ingress.

No cloud resources have been created and no money has been spent.

### DONE: Vercel production deployment

The FastAPI API is deployed on the free Vercel Hobby plan and verified at
<https://self-healing-ai-gitops-platform.vercel.app>. See the
[Optional Vercel API hosting](#optional-vercel-api-hosting) section above. This
does not replace the Kubernetes/GitOps deployment, which remains blocked on
domain, Hetzner/Cloudflare authorization, and paid-infrastructure approval.

### BLOCKED: Live incident scenarios

`scripts/diagnostics/inject-fault.sh` is written but has never run against a live
cluster. It is demo-only and temporarily disables ArgoCD auto-sync.

## Deployment checklist

Use this order. Each item must be checked off only after it succeeds.

### Repository and supply chain

- [ ] Rotate the GitHub PAT that was found in `/home/mahesh/.git/config` (user action; never commit that file).
- [x] `gh auth refresh -s workflow` (user action).
- [x] Create the public GitHub repository `self-healing-ai-gitops-platform` under `maheshkumarcharan110-cloud`.
- [x] Push `main`; confirm CI is green.
- [x] Tag `v1.0.0`; confirm the publish workflow pushes both images to GHCR with SBOM and provenance.
- [x] Review digest-pin PR #7 and confirm CI/security checks are green.
- [x] Merge digest-pin PR #7 after human approval (`224ad6b`, merged 2026-12-03).

### Vercel API (optional, free Hobby)

- [x] Install Vercel CLI 68.5.0 and authenticate as `maheshkumarcharan110-cloud`.
- [x] Create project `self-healing-ai-gitops-platform` under scope `cyber-c03f` on the Hobby plan.
- [x] Set Root Directory `app`, FastAPI preset, pinned install command, and Python 3.12.
- [x] Connect GitHub repo `maheshkumarcharan110-cloud/self-healing-ai-gitops-platform` with Production Branch `main`.
- [x] Set production env vars: `APP_ENVIRONMENT`, `APP_LOG_LEVEL`, `APP_METRICS_ENABLED`, `APP_DOCS_ENABLED`, `APP_DEMO_MODE`, `APP_FAULT_MODE`.
- [x] Deploy and verify `/health` 200, `/api/info` 200, `/docs` 404, `/metrics` 404 over HTTPS.
- [x] Confirm no paid add-ons, domain purchase, or DNS change.
- [ ] Review and merge PR #8 after explicit user approval.
- [ ] Confirm the first Git-driven production deployment from `main` after merge.
- [ ] Monitor Hobby-plan function, bandwidth, and build usage.

### Server and DNS

- [ ] Confirm the domain and the DNS provider account.
- [ ] Approve the Hetzner server cost and create a 4 vCPU / 8 GB / 80 GB instance.
- [ ] Configure the Hetzner Cloud Firewall: inbound 22 from the admin IP, 80 and 443 from anywhere; no public 6443.
- [ ] Point an `A`/`AAAA` record for the app host at the server; keep Cloudflare proxying off until the certificate is issued.
- [ ] Harden SSH (key-only, no root login) and create a non-root sudo user.
- [ ] Install k3s with `scripts/setup/bootstrap-k3s.sh`.
- [ ] Install cert-manager with `scripts/setup/install-cert-manager.sh` and a real `DOMAIN_ADMIN_EMAIL`.
- [ ] Install Kyverno with `scripts/setup/install-kyverno.sh`.
- [ ] Install ArgoCD with `scripts/setup/install-argocd.sh`.
- [ ] Change the ArgoCD admin password and delete the initial-admin secret.

### GitOps and application

- [ ] Create the `ai-agent-secrets` secret with `scripts/setup/create-agent-secret.sh`.
- [ ] Apply the root Application with `scripts/deploy/bootstrap-gitops.sh`.
- [ ] Wait for all Applications to be `Synced` and `Healthy`.
- [ ] Set `ingress.enabled: true` and the real `host` in `gitops/environments/production/app-values.yaml` through a reviewed PR.
- [ ] Confirm the certificate is issued and `https://<domain>/health` returns 200 with HSTS.
- [ ] Run `scripts/validation/validate-platform.sh` with `APP_URL=https://<domain>`.
- [ ] Confirm only the app is publicly reachable; ArgoCD, Grafana, Prometheus, Alertmanager, and the agent stay private.
- [ ] Run at least one demo scenario end to end and confirm a human-reviewed PR is produced.
- [ ] Confirm alert delivery and the agent webhook authenticate correctly.

### Operations

- [ ] Schedule k3s etcd snapshots and verify a restore on a scratch server.
- [ ] Document the log retention and disk-usage limits for Prometheus and the agent PVC.
- [ ] Record the on-call rotation and escalation path.
- [ ] Enable Dependabot alerts and scheduled security scans.

## Known gaps and honest limitations

- No local Docker build or container runtime test has been performed. Images
  were built successfully in GitHub Actions but have never been run as containers.
- No Kubernetes cluster has been created, so no manifest has been applied for real.
- The AI agent's live Kubernetes/Prometheus collectors and GitHub PR creation are unit-tested with mocks, not exercised against GitHub or a cluster.
- The optional LLM path is implemented but disabled (`AGENT_LLM_PROVIDER=none`); it has not been tested against a real provider.
- `PR_TOKEN` is not configured, so the publish workflow uses `GITHUB_TOKEN`. The initial PR #7 run failed with a GitHub workflow-file error and produced no jobs; reopening the PR produced a full green run. Configure a fine-grained `PR_TOKEN` and confirm automatic checks before the next release.
- Dependabot PR #1 (ruamel.yaml `<0.20`) is open and green after rebasing onto the corrected workflow; it was not merged.
- `monitoring/prometheus/values.yaml` uses emptyDir storage by default. It is not durable; switch to a PVC before relying on long-term metrics.
- The ArgoCD admin UI is intentionally not exposed. There is no SSO in this budget configuration.
- `kubeconform` skips the ServiceMonitor CRD schema because the schema is not bundled locally; CI uses `-ignore-missing-schemas` for the same reason.
- The cluster issuer email and host remain placeholders until the domain is confirmed.
- The Vercel API host is deployed on the free Hobby plan and is stateless, so it
  is not a substitute for the cluster's Prometheus, agent, or GitOps loop. The
  initial production deployment came from the feature branch; PR #8 is still
  open. Future `main` deployments depend on the Git integration and the merged
  configuration.
