# Maintenance

## Cadence

| Frequency | Task |
| --- | --- |
| Daily | Health checks, alert review, agent PR/report review |
| Weekly | Dependabot PRs, security scan review, certificate/PVC/disk check |
| Monthly | OS patching, token rotation, RBAC review, log pruning |
| Quarterly | Restore drill, k3s/Helm upgrade planning, cost review |
| Annually | Domain renewal, architecture review, threat-model review |

## Dependency updates

Dependabot opens weekly PRs for pip, Docker base images, and GitHub Actions.

Rules:

1. Read the changelog for major updates.
2. Let CI run: lint, types, tests, manifests, policies, security scans.
3. For base-image updates, confirm the app still starts and the image remains
   non-root with the same entrypoint.
4. Merge through a reviewed PR; never bypass CI.
5. Tag a release after merge so images are rebuilt and digests pinned.

Do not bulk-merge dependency PRs. A green pipeline is necessary, not sufficient.

## Kubernetes and chart upgrades

### k3s

1. Read the k3s release notes and Kubernetes deprecation notices.
2. Take a datastore snapshot.
3. Pick a maintenance window.
4. Install the pinned version:
   ```bash
   curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION=<version> sh -
   ```
5. Verify nodes, pods, ArgoCD, certificates, and the public endpoint.
6. Roll back by reinstalling the previous version and restoring the snapshot if
   needed.

### Helm charts

Chart versions live in:

- `gitops/applications/monitoring.yaml` (kube-prometheus-stack)
- `scripts/setup/install-argocd.sh` (ArgoCD)
- `scripts/setup/install-kyverno.sh` (Kyverno)
- `scripts/setup/install-cert-manager.sh` (cert-manager)

Change the version in a PR. For ArgoCD-managed charts, update the Application and
let ArgoCD sync. For bootstrap charts, run the install script after review.

### Kyverno major upgrades

Kyverno 1.20 removed legacy `ClusterPolicy` execution. This repository already uses
`policies.kyverno.io/v1` `ValidatingPolicy`. Before any Kyverno upgrade:

```bash
make policy-test
```

Re-run the policy tests with the new CLI version. Check that the CRD API version is
still served.

## Certificate management

cert-manager renews certificates automatically. Monitor:

```bash
kubectl get certificates -A
kubectl get certificaterequests -A
```

If renewal fails, see [troubleshooting.md](troubleshooting.md). Do not disable
HTTP-01 or change the issuer to staging for production.

## Secret rotation

Rotate quarterly and after any suspected exposure:

```bash
export AGENT_GITHUB_TOKEN=...
export AGENT_ALERT_WEBHOOK_TOKEN=...
./scripts/setup/create-agent-secret.sh
kubectl -n ai-agent rollout restart deploy/ai-agent
```

Update the Alertmanager webhook token in the same change. Confirm the agent webhook
still returns 401 without the token and 202 with it.

## Log and data retention

- Prometheus: `retention: 7d`, `retentionSize: 8GB` (emptyDir). Adjust with disk
  headroom in mind.
- Alertmanager: 120h.
- Agent PVC: 1 GiB. Archive reports and truncate the audit log before it fills.
- Container logs: node-local; collect diagnostics before restarting.

```bash
kubectl -n ai-agent exec deploy/ai-agent -- du -sh /app/audit /app/incidents
```

## Capacity review

Check monthly:

```bash
kubectl top nodes
kubectl top pods -A --sort-by=memory | head -20
df -h /
```

If the node is consistently above ~80% memory, reduce non-critical components or
move to a larger server. Do not remove limits to "make room"; that hides the
problem and risks node-wide OOM.

## Security maintenance

- Review the scheduled Trivy/Checkov/gitleaks results weekly.
- Re-run `make security` before each release.
- Review Kyverno policy reports for violations.
- Review RBAC and namespace exclusions quarterly.
- Keep branch protection and required checks enabled.
- Confirm the GitHub token remains fine-grained and repository-scoped.
- Remove stale deploy keys and collaborators.

## Change management

Every change follows the same path:

1. Branch.
2. Small diff.
3. CI green.
4. Human review.
5. Merge.
6. ArgoCD sync.
7. Verify.
8. Record the rollback path.

Emergency changes use the break-glass procedure in
[incident-response.md](incident-response.md) and are followed by a normal PR.

## Documentation upkeep

Update the relevant doc in the same PR when behavior changes. Keep
[docs/PROJECT_PROGRESS.md](PROJECT_PROGRESS.md) honest: mark items BLOCKED until
they are actually executed.
