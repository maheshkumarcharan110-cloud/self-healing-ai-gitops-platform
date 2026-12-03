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
| 2 | FastAPI demo application | DONE | 18 tests pass, 89% coverage, ruff and strict mypy clean. |
| 3 | AI incident agent | DONE | 86 tests pass, 76% coverage, ruff and strict mypy clean. |
| 4 | Helm charts and Kubernetes policy | DONE | Both charts lint; 16 rendered resources validate with kubeconform; 14/14 Kyverno tests pass against 8 CEL `ValidatingPolicy` resources. |
| 5 | GitOps with ArgoCD | IMPLEMENTED | App-of-apps, child Applications, ArgoCD/Kyverno/cert-manager values, ClusterIssuers, and bootstrap scripts are written. Not yet applied to a cluster. |
| 6 | CI/CD and supply chain | IMPLEMENTED | CI, publish, and scheduled security workflows are written. GitHub push is **BLOCKED** until the token has the `workflow` scope. |
| 7 | Security hardening and scanning | DONE (local) | Trivy config/secret clean, hadolint clean, Checkov 0 failures, gitleaks no leaks. Docker image build is **BLOCKED** (Docker absent). |
| 8 | Documentation | DONE | README and `docs/` cover architecture, install, deploy, security, incidents, operations, cost, backup, and maintenance. |
| 9 | Local integration validation | BLOCKED | Docker is not installed and sudo requires a password, so images cannot be built or run locally. |
| 10 | Cloud deployment | BLOCKED | Needs the real domain, Hetzner/Cloudflare authorization, and explicit approval for paid infrastructure. |
| 11 | Live self-healing scenarios | BLOCKED | Requires a deployed cluster and published images. |

## Verified locally

Commands were run from the repository root on 2026-12-03. The initial commit
contains the full implementation and the working tree was clean after all gates
passed.

| Check | Result |
| --- | --- |
| `cd app && pytest --cov=src` | 18 passed, 89% coverage |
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
| `actionlint` | run after the Git repository is initialized (see below) |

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

### BLOCKED: Push workflows to GitHub

`gh auth status` currently grants `gist`, `read:org`, and `repo`, but not
`workflow`. GitHub rejects pushes that add or modify `.github/workflows/*` without
that scope. The user must run:

```bash
gh auth refresh -s workflow
# add write:packages only if publishing manually outside GitHub Actions
```

After refreshing, create the public repository and push (see `docs/deployment.md`).

### BLOCKED: Cloud deployment

The following are unknown or not authorized:

- The real domain name. Code uses `app.example.invalid` and
  `DOMAIN_NAME_PLACEHOLDER`.
- Hetzner API/project access and approval to create a paid server.
- Cloudflare API access for DNS.
- A decision to enable the public ingress.

No cloud resources have been created and no money has been spent.

### BLOCKED: Live incident scenarios

`scripts/diagnostics/inject-fault.sh` is written but has never run against a live
cluster. It is demo-only and temporarily disables ArgoCD auto-sync.

## Deployment checklist

Use this order. Each item must be checked off only after it succeeds.

### Repository and supply chain

- [ ] Rotate the GitHub PAT that was found in `/home/mahesh/.git/config` (user action; never commit that file).
- [ ] `gh auth refresh -s workflow` (user action).
- [ ] Create the public GitHub repository `self-healing-ai-gitops-platform` under `maheshkumarcharan110-cloud`.
- [ ] Push `main`; confirm CI is green.
- [ ] Tag `v1.0.0`; confirm the publish workflow pushes both images to GHCR with SBOM and provenance.
- [ ] Review and merge the digest-pin pull request opened by the publish workflow.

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

- No Docker build or container runtime test has been performed.
- No Kubernetes cluster has been created, so no manifest has been applied for real.
- The AI agent's live Kubernetes/Prometheus collectors and GitHub PR creation are unit-tested with mocks, not exercised against GitHub or a cluster.
- The optional LLM path is implemented but disabled (`AGENT_LLM_PROVIDER=none`); it has not been tested against a real provider.
- `monitoring/prometheus/values.yaml` uses emptyDir storage by default. It is not durable; switch to a PVC before relying on long-term metrics.
- The ArgoCD admin UI is intentionally not exposed. There is no SSO in this budget configuration.
- `kubeconform` skips the ServiceMonitor CRD schema because the schema is not bundled locally; CI uses `-ignore-missing-schemas` for the same reason.
- The cluster issuer email and host remain placeholders until the domain is confirmed.
