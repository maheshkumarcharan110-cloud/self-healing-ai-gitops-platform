# Architecture

## Goals

- Demonstrate an AI-assisted incident workflow that is safe enough for a real
  production team to adopt.
- Keep Git as the only source of desired state.
- Run on one small, cheap node without a managed control plane.
- Expose only the application publicly; keep every admin surface private.
- Make every automated decision auditable and reversible.

## Non-goals

- Multi-tenant isolation or hard multi-tenancy.
- High availability across nodes or regions.
- A managed LLM service or a model-training pipeline.
- Replacing human on-call judgement.

## Runtime topology

```mermaid
flowchart TB
  subgraph Internet
    user[User]
    acme[Let's Encrypt ACME]
  end

  subgraph VPS["Hetzner VPS - k3s single node"]
    subgraph edge["kube-system"]
      traefik[Traefik]
      svclb[ServiceLB]
    end
    subgraph appns["demo-app (PSA restricted)"]
      app1[FastAPI pod]
      app2[FastAPI pod]
      appsvc[Service]
    end
    subgraph mon["monitoring (PSA privileged for node-exporter)"]
      prom[Prometheus]
      am[Alertmanager]
      graf[Grafana]
      operator[Prometheus Operator]
    end
    subgraph agentns["ai-agent (PSA restricted)"]
      agent[AI agent]
      pvc[(Audit / reports PVC)]
    end
    subgraph argons["argocd (PSA restricted)"]
      argo[ArgoCD server/controller/repo]
    end
    subgraph kyv["kyverno"]
      admission[Admission controller]
      background[Background controller]
    end
    subgraph cm["cert-manager"]
      certmgr[cert-manager]
    end
  end

  user -->|HTTPS 443| traefik --> appsvc --> app1 & app2
  acme -->|HTTP-01| traefik
  prom -->|scrape /metrics| appsvc
  prom -->|alerts| am -->|webhook| agent
  agent -->|GET pods/events/logs| app1
  agent -->|query| prom
  agent -->|read files + open PR| github[(GitHub)]
  argo -->|watch Git| github
  argo -->|apply| appns & mon & agentns
  admission -.->|deny non-compliant pods| appns
```

## Components

### Demo application (`app/`)

- FastAPI service with `/`, `/health`, `/ready`, `/api/info`, `/metrics`.
- JSON logging with request IDs, security headers, Prometheus metrics, exception
  handlers.
- Demo-only fault injection (`APP_DEMO_MODE=true`) supports `startup_crash`,
  `readiness_fail`, `liveness_fail`, `error_5xx`, and `memory_leak`.
- Production values keep `APP_DEMO_MODE=false`.
- Multi-stage image runs as UID 10001, non-root, read-only root filesystem.

### AI agent (`ai-agent/`)

- **Collectors:** Kubernetes (pods, events, logs), Prometheus (alert/query), Git
  (recent commits and the target values file).
- **Diagnosis:** deterministic rule engine keyed on incident signatures. An
  optional OpenAI-compatible LLM can enrich the diagnosis, but its output is
  contained and never trusted for actions.
- **Remediation:** deterministic templates for known signatures; the LLM can
  propose a bounded change for unknown signatures.
- **Validator:** hard safety boundary. Rejects path escapes, disallowed files,
  too many files, unsafe images, privileged settings, and any attempt to weaken
  security controls.
- **Delivery:** GitHub Git Data API creates a branch, commits the change, and
  opens a PR. The agent cannot merge.
- **Audit:** JSONL audit log and Markdown incident report per incident, persisted
  on a PVC.
- **API:** `/webhook/alertmanager`, `/healthz`, `/readyz`, `/metrics`, and a CLI.

### GitOps (`gitops/`)

ArgoCD uses an app-of-apps pattern:

| Sync wave | Application | Source |
| --- | --- | --- |
| -3 | `namespaces` | `kubernetes/namespaces` |
| -2 | `security-policies` | `kubernetes/policies` |
| 0 | `demo-app` | `helm/application` + production values |
| 0 | `monitoring` | kube-prometheus-stack 65.5.0 + values |
| 1 | `ai-agent` | `helm/ai-agent` + production values |
| 2 | `monitoring-extras` | alerts, AlertmanagerConfig, dashboards |

ArgoCD, cert-manager, and Kyverno are bootstrap components installed by scripts
because they must exist before the applications that depend on their CRDs.

### Security policies (`kubernetes/policies/`)

Eight CEL `ValidatingPolicy` resources (Kyverno 1.20, `policies.kyverno.io/v1`):

1. No privileged containers.
2. Require `runAsNonRoot=true`.
3. Require CPU and memory limits.
4. Only `ghcr.io/` images.
5. No `hostNetwork`, `hostPID`, or `hostIPC`.
6. Require `RuntimeDefault` seccomp.
7. Require read-only root filesystem.
8. No mutable `:latest` tags.

Platform namespaces are excluded with a CEL `matchCondition` on
`request.namespace`, so Kyverno's own controllers and monitoring agents can run.

## Incident flow

```mermaid
sequenceDiagram
  participant P as Prometheus
  participant AM as Alertmanager
  participant A as AI agent
  participant K as Kubernetes API (read)
  participant G as GitHub
  participant H as Human
  participant AR as ArgoCD

  P->>AM: alert fires (e.g. PodCrashLooping)
  AM->>A: POST /webhook/alertmanager (bearer token)
  A->>K: get pods, events, logs (read-only)
  A->>P: query corroborating metrics
  A->>G: read target values file
  A->>A: diagnose + generate + validate
  A->>G: create branch, commit, open PR
  A->>A: write audit log + Markdown report
  H->>G: review evidence, approve, merge
  G->>AR: new commit on main
  AR->>K: reconcile the Deployment
  K-->>P: metrics recover
```

The agent may decide that no safe automated change exists. In that case it still
writes a report and marks the incident as needing manual review. That is a success
path, not a failure.

## Trust boundaries

| Boundary | Control |
| --- | --- |
| Internet to app | TLS at Traefik, HSTS and security headers, only `/` exposed |
| Internet to admin | No ingress for ArgoCD/Grafana/Prometheus/Alertmanager; SSH tunnel or VPN |
| Agent to Kubernetes | Read-only Role in `demo-app`; no secrets access |
| Agent to GitHub | Fine-grained token scoped to one repo, contents + pull requests |
| Agent to LLM | Optional; evidence is redacted and size-capped; output cannot execute |
| CI to registry | `GITHUB_TOKEN` with `packages: write`, scoped to the job |
| Workloads | PSA `restricted`, Kyverno admission, NetworkPolicies |
| Secrets | Created out-of-band; never in Git; not logged |

## Design decisions

### CEL policies instead of legacy ClusterPolicy

Kyverno 1.20 removed execution of legacy `kyverno.io/v1` `ClusterPolicy`. The
project uses the supported `policies.kyverno.io/v1` `ValidatingPolicy` API and is
tested with Kyverno CLI 1.20. This avoids pinning an end-of-life policy engine.

### Digest pinning, not `latest`

The publish workflow builds with SBOM and provenance, then opens a PR that pins
`image.digest` in the production values. Kyverno also rejects `:latest`. A human
merges the digest PR, so an image cannot reach the cluster without review.

### Rule-first diagnosis

The deterministic engine handles known signatures without an LLM. This keeps the
system useful with no external AI dependency, makes tests reproducible, and
removes prompt-injection risk from the common path. The LLM is optional and its
output still passes the same validator.

### No direct cluster writes

The agent's service account cannot patch, create, or delete workload resources.
Remediation is a Git change plus ArgoCD reconciliation. This gives review, audit,
rollback, and policy enforcement for free.

### Single node, honest trade-offs

One node keeps cost low but has no node-level redundancy. The app runs two
replicas with a PodDisruptionBudget, but a node failure takes everything down
until recovery. Backups and fast rebuild matter more than fake HA here.

## Optional Vercel API host

Vercel is an **additional, optional** public host for the stateless FastAPI API.
It is not part of the GitOps control loop and does not replace Kubernetes.

```mermaid
flowchart LR
  user[Public client] --> vercel[Vercel Function<br/>FastAPI src.main:app]
  user --> ingress[Traefik ingress]
  ingress --> pods[FastAPI pods in k3s]
  argo[ArgoCD] --> pods
  prom[Prometheus] --> pods
```

- On Vercel: `/`, `/health`, `/ready`, `/api/info`; `/metrics` and `/docs` exist
  in code but are disabled by production environment variables.
- Outside Vercel: the agent, ArgoCD, Kyverno, cert-manager, Prometheus,
  Alertmanager, Grafana, Docker images, and all Kubernetes workloads.
- Vercel Functions are stateless and request-scoped, so in-memory metrics, fault
  counters, uptime, and any background loop are not durable or shared.
- Deployment configuration is in `app/vercel.json`, `app/.python-version`, and
  `app/pyproject.toml`. The optional public API is deployed on the free Hobby
  plan at <https://self-healing-ai-gitops-platform.vercel.app>. See
  [vercel-deployment.md](vercel-deployment.md).

## Failure modes and responses

| Failure | Detection | Response |
| --- | --- | --- |
| App crash loop | `KubePodCrashLooping` alert | Agent reads logs/events, proposes a values fix, opens PR |
| Readiness failure | `KubePodNotReady` | Agent inspects probes and dependency checks |
| OOM kill | `KubeContainerOOMKilled` | Agent raises memory limits within a bounded template |
| Node down | `KubeNodeNotReady` | Page a human; no automated node replacement in this scope |
| ArgoCD OutOfSync | ArgoCD health + alert | Human inspects diff; agent can explain the drift |
| Certificate expiry | `CertificateExpiringSoon` | cert-manager renews; page if renewal fails |
| Agent cannot reach GitHub | Agent logs + `AgentWorkflowFailed` | Human triages; no partial Git writes |
| Agent webhook unauthenticated | 401 + metric | Check secret/token rotation |

## Data retention

- Prometheus: 7 days or 8 GB, whichever comes first (emptyDir by default).
- Alertmanager: 120 hours.
- Agent audit/reports: 1 GiB PVC; rotate or export before it fills.
- Kubernetes logs: container runtime default; not shipped off-node.

## Extension points

- Add a second environment by copying `gitops/environments/production` and adding
  an Application.
- Replace the rule engine behind the same `DiagnosisEngine` interface.
- Add a real LLM provider by implementing the existing provider interface.
- Add SSO to ArgoCD/Grafana when the user base grows beyond one operator.
- Move from single-node k3s to a managed control plane without changing the
  charts or the agent.
