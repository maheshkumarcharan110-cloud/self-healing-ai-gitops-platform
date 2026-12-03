# Security model

## Principles

1. **Least privilege everywhere.** The agent reads one namespace; CI tokens are
   scoped per job; the app service account mounts no token.
2. **Git is the only write path.** The agent proposes changes; humans merge;
   ArgoCD applies.
3. **Deny by default.** NetworkPolicies, Pod Security Admission, and Kyverno all
   start from "no", with explicit, narrow allowances.
4. **No secrets in Git.** Placeholders only; real values are created out of band.
5. **Verify supply chain inputs.** Images are digest-pinned, built with SBOM and
   provenance, and scanned.

## Threat model

| Adversary / risk | Impact | Primary controls |
| --- | --- | --- |
| Internet attacker | App exploit, data theft | TLS, minimal app surface, non-root, read-only rootfs, seccomp, NetworkPolicy, resource limits |
| Compromised app pod | Lateral movement | PSA `restricted`, no token, no host access, egress limited to DNS, Kyverno policies |
| Compromised agent pod | Repo or cluster manipulation | Read-only RBAC, no Secrets access, scoped GitHub token, validator, human merge |
| Malicious PR | Backdoor or privilege escalation | Branch protection, required review, CI, Kyverno at admission |
| Supply-chain attack | Malicious image | GHCR-only policy, digest pinning, SBOM, provenance, Trivy, Dependabot |
| Secret leakage | Account takeover | No secrets in Git, gitleaks, out-of-band secrets, redaction, rotation |
| Prompt injection via logs/events | Agent takes attacker-chosen action | Rule-first path, evidence redaction, hard validator, no tool execution from LLM output |
| Accidental admin exposure | Full platform takeover | No ingress for ArgoCD/Grafana/Prometheus/Alertmanager; SSH tunnel only |
| Node loss | Full outage | Backups, rebuild runbook, Git as source of truth |

## Agent safety boundary

The agent is the most sensitive component because it has a GitHub token. Its
controls are layered:

### Cluster access

- A namespaced `Role` grants only `get`, `list`, `watch` on pods, pods/log,
  events, deployments, and replicasets in `demo-app`.
- No Secrets, ConfigMaps, RBAC, CRDs, or write verbs.
- No cluster-wide role binding.
- The service account token is mounted because the Kubernetes client needs it.

### Change validation

`ai-agent/src/remediation/validator.py` rejects a proposal if it:

- Touches a path outside `helm/` or `gitops/environments/`.
- Uses `..`, an absolute path, or a symlink escape.
- Changes more than `AGENT_MAX_FILES_CHANGED` files or a file over the size cap.
- Changes an image to a non-GHCR registry, `:latest`, or an unapproved tag.
- Sets `privileged: true`, disables `runAsNonRoot`, removes limits, enables host
  access, or weakens seccomp/read-only rootfs.
- Conflicts with the current file content or produces an empty diff.

The validator runs on every proposal, including LLM-generated ones. A rejected
proposal becomes a manual-review report, never a PR.

### Delivery

- `AGENT_DRY_RUN=true` by default. Production sets it to `false` only after the
  secret and branch protections exist.
- The GitHub client uses the Git Data API and cannot merge.
- The token is fine-grained and scoped to one repository.
- The PR body includes the incident ID, evidence summary, risk, rollback, and
  validation steps.
- Branches use the `ai-fix/` prefix and PRs carry `ai-remediation` and
  `needs-human-review` labels.

### Prompt injection

Evidence from logs and events is untrusted. The LLM receives redacted, length-capped
text with explicit instructions that evidence is data, not instructions. Even if
the model is manipulated, it can only propose a diff, which the validator checks.
There is no tool-calling loop and no shell execution.

### Audit

Every step is appended to `audit/incidents.jsonl` and a Markdown report is written
to the PVC. Events include incident detection, evidence collection, diagnosis,
proposal generation, validation result, delivery decision, and errors. Secrets are
redacted before logging.

## Kubernetes controls

### Pod Security Admission

| Namespace | PSA profile | Reason |
| --- | --- | --- |
| `demo-app` | `restricted` | Application workloads |
| `ai-agent` | `restricted` | Agent workload |
| `argocd` | `restricted` | ArgoCD components |
| `kyverno` | `restricted` (chart-managed) | Policy engine |
| `cert-manager` | `restricted` (chart-managed) | Certificate automation |
| `monitoring` | `privileged` | node-exporter and host metrics require it |

### Kyverno policies

Eight `policies.kyverno.io/v1` `ValidatingPolicy` resources enforce:

- No privileged containers.
- `runAsNonRoot=true` on every container.
- CPU and memory limits on every container.
- Only `ghcr.io/` images.
- No `hostNetwork`, `hostPID`, or `hostIPC`.
- `seccompProfile.type=RuntimeDefault`.
- `readOnlyRootFilesystem=true`.
- No `:latest` tags.

Policies exclude platform namespaces by name so Kyverno, monitoring, and
cert-manager can run. They are tested with 7 fixtures and 14 assertions; see
`security/kyverno/tests/`.

### NetworkPolicies

- App: ingress only from `kube-system` (Traefik) and `monitoring` on port 8000;
  egress only DNS.
- Agent: ingress only from `monitoring` (webhook); egress to DNS, the Kubernetes
  API, and HTTPS for GitHub/LLM.
- Default-deny is not applied cluster-wide; namespaces without a policy still
  allow all traffic. Add default-deny policies before adding sensitive workloads.

### RBAC

- App service account: no token, no bindings.
- Agent: namespaced read-only Role described above.
- ArgoCD: cluster-admin by necessity for app-of-apps. This is a high-value target;
  keep the UI private.
- `kubernetes/rbac/agent-rbac.yaml` is reference documentation. The Helm chart is
  the canonical applied RBAC. Do not apply both with different names.

## Secrets

- `.env`, kubeconfigs, tokens, and private keys are gitignored.
- `.env.example` contains placeholders only.
- The agent secret is created with `scripts/setup/create-agent-secret.sh` from
  environment variables; values are never written to disk or echoed.
- The ArgoCD initial admin secret is deleted after the password is changed.
- The agent reads credentials from environment variables sourced from a Kubernetes
  Secret. This is accepted risk (Checkov `CKV_K8S_35` is suppressed with a
  justification); move to file-based secrets if the threat model tightens.
- Rotate the GitHub token and webhook token on a schedule and after any suspected
  exposure.

### If a token leaks

1. Revoke it in GitHub immediately.
2. Rotate the webhook token.
3. Recreate `ai-agent-secrets`.
4. Restart the agent.
5. Review `audit/incidents.jsonl` and recent PRs/branches for unauthorized
   activity.
6. If the leaked token was the one found in the parent home directory's
   `.git/config`, rotate it and do not commit that file.

## Supply chain

- Images are built only by the publish workflow with `provenance: mode=max` and
  `sbom: true`.
- Production values pin `image.digest`; a human merges the pin PR.
- Kyverno rejects non-GHCR images and mutable tags.
- CI runs Trivy, Checkov, hadolint, gitleaks, Kyverno tests, and actionlint.
- Dependabot proposes dependency and base-image updates weekly.
- GitHub Actions use least-privilege `permissions` blocks; publish jobs request
  only the scopes they need.

## Verified security results (local, 2026-12-03)

| Scan | Result |
| --- | --- |
| Trivy config (HIGH/CRITICAL) | 0 findings |
| Trivy secret scan | 0 findings |
| hadolint (both Dockerfiles) | 0 findings |
| Checkov (Dockerfile, Kubernetes, Helm) | 0 failed checks |
| gitleaks (working tree) | 0 leaks |
| Kyverno policy tests | 14/14 passed |

These results cover the repository contents, not a running cluster or a published
image.

## Residual risks and gaps

- **Single node.** No node-level HA. A node loss is an outage until rebuild.
- **No runtime detection.** There is no Falco/Tetragon/eBPF runtime security.
- **No image signature verification at admission.** SBOM/provenance exist, but
  Kyverno does not verify a cosign signature yet. Add `ImageValidatingPolicy` and
  keyless verification before claiming full supply-chain enforcement.
- **Environment-variable secrets.** Accepted for a single-operator demo; use
  mounted files and a CSI driver for stronger isolation.
- **ArgoCD is cluster-admin.** Required for app-of-apps; mitigated by keeping it
  private and using SSO later.
- **No SSO.** ArgoCD and Grafana use local accounts. Add OIDC before multiple
  operators.
- **No cluster-wide default-deny.** Add it when the namespace set stabilizes.
- **LLM path unverified.** It is disabled by default and has not been tested
  against a real provider.
- **Backup restore unverified.** The procedure is documented but has not been
  rehearsed on a scratch node.
- **Policy exclusions by namespace name.** A user who can create namespaces could
  try to land in an excluded name. RBAC should restrict namespace creation.

## Reporting a vulnerability

Do not open a public issue for a suspected vulnerability. Contact the repository
owner privately with reproduction steps and impact. Rotate any exposed credential
first.
