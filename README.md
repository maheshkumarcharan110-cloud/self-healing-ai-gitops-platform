# Self-Healing AI GitOps Platform

A production-minded reference implementation of an AI-assisted incident response
loop on Kubernetes. A FastAPI demo service runs on a single-node k3s cluster,
Prometheus/Alertmanager detect failures, and a Python agent diagnoses the incident
and opens a **human-reviewed pull request** that fixes the GitOps values. ArgoCD
remains the only component that changes cluster state.

> **Status:** the application, agent, charts, policies, CI, and security scans are
> implemented and validated locally. The FastAPI API is also deployed publicly on
> Vercel's free Hobby plan at
> <https://self-healing-ai-gitops-platform.vercel.app> (health:
> `/health`). The full Kubernetes/GitOps platform remains **blocked** for cloud
> deployment until a real domain, Hetzner/Cloudflare authorization, and
> paid-infrastructure approval are provided. No paid cloud resources exist. See
> [docs/PROJECT_PROGRESS.md](docs/PROJECT_PROGRESS.md).

## Why this exists

Most "self-healing" demos let an AI mutate a live cluster with `kubectl`. That is
unacceptable for production: it bypasses review, CI, policy, and audit. This
project keeps the loop safe:

1. **Detect** with Prometheus alerts.
2. **Diagnose** with deterministic rules (and an optional, bounded LLM).
3. **Propose** a minimal change to Git (usually a Helm values file).
4. **Validate** the change against a hard allowlist/denylist.
5. **Open a pull request** with evidence, risk, rollback, and validation steps.
6. **Require a human** to review and merge.
7. **Let ArgoCD** reconcile the merged change.

The agent has no write permission to the Kubernetes API, never merges its own
PRs, and never handles production credentials directly.

## Architecture

```mermaid
flowchart LR
  U[User] -->|HTTPS| T[Traefik]
  T --> A[FastAPI demo app]
  A -->|/metrics| P[Prometheus]
  P --> AM[Alertmanager]
  AM -->|webhook| G[AI incident agent]
  G -->|read-only| K[Kubernetes API]
  G -->|read-only| P
  G -->|read-only| GH[(GitHub repo)]
  G -->|opens PR| GH
  GH -->|review + merge| AR[ArgoCD]
  AR -->|sync| K
  K --> A
```

| Layer | Component |
| --- | --- |
| Runtime | k3s on one Hetzner VPS (4 vCPU / 8 GB / 80 GB) |
| Ingress + TLS | Traefik, cert-manager, Let's Encrypt |
| App | FastAPI, non-root, read-only rootfs, Prometheus metrics |
| Agent | FastAPI webhook + CLI, deterministic rules, optional OpenAI-compatible LLM |
| GitOps | ArgoCD app-of-apps, Helm charts, external values files |
| Security | Kyverno CEL `ValidatingPolicy`, PSA labels, NetworkPolicies, RBAC |
| Supply chain | GHCR, digest pinning, SBOM + provenance, Trivy, Checkov, gitleaks, hadolint |
| Observability | kube-prometheus-stack, Alertmanager, three Grafana dashboards |

## Safety invariants

These are enforced in code and policy, not just documented:

- The agent **never** calls the Kubernetes write API. Its role grants `get`, `list`,
  and `watch` on pods, events, and logs in `demo-app` only.
- The agent's remediation validator rejects changes outside `helm/` and
  `gitops/environments/`, more than three files, unknown image registries,
  privileged containers, and attempts to disable security controls.
- `AGENT_DRY_RUN=true` is the default. Production explicitly opts in to PR
  creation, and still cannot merge.
- The webhook fails closed when authentication is required but the token is
  missing.
- Git is the only desired state. ArgoCD is the only writer to the cluster.
- Kyverno denies privileged containers, host access, mutable `latest` tags,
  non-GHCR images, containers without limits, root users, writable root
  filesystems, and non-`RuntimeDefault` seccomp.
- No secret, kubeconfig, token, or private key is committed. Secrets are created
  out-of-band and injected as a Kubernetes Secret.

## Repository layout

```
app/                      FastAPI demo service + tests
ai-agent/                 Incident agent, safety validator, CLI, webhook + tests
helm/application/         App chart
helm/ai-agent/            Agent chart (RBAC, PVC, NetworkPolicy)
gitops/
  applications/           ArgoCD child Applications
  argocd/                 Root app-of-apps + ArgoCD values
  environments/           Production values (the agent's only write target)
  cert-manager/           cert-manager values
  kyverno/                Kyverno values
kubernetes/
  namespaces/             Namespaces with PSA labels
  policies/               8 Kyverno CEL ValidatingPolicies
  networking/             Let's Encrypt ClusterIssuers
  rbac/                   Reference RBAC (chart is canonical)
monitoring/               kube-prometheus-stack values, alerts, dashboards
security/                 Trivy/Checkov configs and Kyverno tests
scripts/                  Setup, deploy, validation, diagnostics, fault injection
docs/                     Architecture, install, deploy, security, runbooks
```

## Quick start (local, no cluster)

Prerequisites: Python 3.12+, `make`, and the validation tools listed in
[docs/installation.md](docs/installation.md). The repository already contains
frozen requirements.

```bash
make setup-dev          # create app/.venv and ai-agent/.venv
make lint typecheck     # ruff + strict mypy
make test               # 26 app tests + 86 agent tests
make manifests          # helm lint, render, kubeconform
make policy-test        # Kyverno policy unit tests
make security           # Trivy, hadolint, gitleaks, Checkov
make check              # all of the above
```

Run the app locally:

```bash
cd app && .venv/bin/uvicorn src.main:app --reload --port 8000
curl -s localhost:8000/health
curl -s localhost:8000/api/info
```

### Optional Vercel API host

Vercel can host **only** the stateless FastAPI API as an additional public
endpoint. It does not run the agent, Docker, Kubernetes, Prometheus, Grafana, or
ArgoCD. Configuration lives in `app/vercel.json`, `app/.python-version`, and
`app/.vercelignore`; the entrypoint is `src.main:app` with Root Directory `app`.
See [docs/vercel-deployment.md](docs/vercel-deployment.md) for environment
variables, deploy steps, and verification. The API is live on the free Hobby
plan at <https://self-healing-ai-gitops-platform.vercel.app>. The root URL serves
a browser-friendly HTML landing page and lists only enabled endpoints; API
clients still receive JSON. The project is Git-connected; future pushes to
`main` deploy automatically. The initial production deployment was created from
`feature/vercel-deployment` with the CLI, so PR #8 still needs review and merge.

Run the agent in dry-run mode against a local repo:

```bash
cd ai-agent && .venv/bin/python -m src.main simulate --incident crash_loop
```

## Deploy

The full sequence is in [docs/deployment.md](docs/deployment.md). Short version:

```bash
# On the fresh VPS
PUBLIC_IP=<ip> ./scripts/setup/bootstrap-k3s.sh
DOMAIN_ADMIN_EMAIL=<email> ./scripts/setup/install-cert-manager.sh
./scripts/setup/install-kyverno.sh
./scripts/setup/install-argocd.sh

# After publishing images and creating the agent secret
./scripts/setup/create-agent-secret.sh
./scripts/deploy/bootstrap-gitops.sh
APP_URL=https://<domain> ./scripts/validation/validate-platform.sh
```

ArgoCD is never exposed publicly. Use an SSH tunnel:

```bash
kubectl -n argocd port-forward svc/argocd-server 8080:443
```

## Demo scenarios

Once deployed, inject a controlled fault:

```bash
make scenario FAULT=readiness_fail
# watch the agent diagnose, then review the PR it opens
make scenario FAULT=none
```

See [docs/scenarios.md](docs/scenarios.md) for the full list and expected agent
behavior.

## What is verified, and what is not

**Verified locally:** app and agent tests, lint, strict typing, Helm lint/render,
kubeconform, 14 Kyverno policy tests, Trivy config/secret scans, hadolint,
Checkov, and gitleaks.

**Verified on Vercel (free Hobby plan):** production deployment
`dpl_DJxwFrBqNKboXPi4SBki2X4X3cYT` at
<https://self-healing-ai-gitops-platform.vercel.app>; `/health` returns HTTP 200
`{"status":"healthy"}`, `/api/info` returns 200 with
`environment=production`, Python `3.12.16`, and docs/metrics disabled; runtime
logs show structured JSON, request IDs, and no startup/import errors.

**Not verified:** local Docker image runs (Docker is unavailable), any live
Kubernetes apply, ArgoCD reconciliation, certificate issuance, LLM calls, and the
demo fault scenarios. These are marked BLOCKED in
[docs/PROJECT_PROGRESS.md](docs/PROJECT_PROGRESS.md) with the exact reason and
unblock steps.

## Cost

The target is roughly **EUR 7-12/month** for the Hetzner server plus free tiers for
Cloudflare DNS, Let's Encrypt, and GHCR public images. Prices must be confirmed at
purchase time. Details and assumptions are in
[docs/cost-estimation.md](docs/cost-estimation.md). The Vercel API host uses the
free Hobby plan only; no paid add-ons, domains, or DNS changes were made.

## Documentation

- [Architecture](docs/architecture.md)
- [Installation](docs/installation.md)
- [Deployment](docs/deployment.md)
- [Vercel deployment (API only)](docs/vercel-deployment.md)
- [Security model](docs/security.md)
- [Incident response](docs/incident-response.md)
- [Operations runbook](docs/operations-runbook.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Demo scenarios](docs/scenarios.md)
- [Cost estimate](docs/cost-estimation.md)
- [Backup and recovery](docs/backup-recovery.md)
- [Maintenance](docs/maintenance.md)
- [Environment report](docs/environment-report.md)
- [Project progress](docs/PROJECT_PROGRESS.md)

## License

MIT. See [LICENSE](LICENSE).
