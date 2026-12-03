# Operations runbook

## Daily

- [ ] Check the public endpoint: `curl -fsS https://<domain>/health`.
- [ ] Check ArgoCD Applications are `Synced`/`Healthy`.
- [ ] Review new alerts and the agent's recent reports/PRs.
- [ ] Confirm no pod is in `CrashLoopBackOff`, `ImagePullBackOff`, or `Pending`.
- [ ] Check node disk and memory headroom.

```bash
kubectl -n argocd get applications
kubectl get pods -A | grep -Ev 'Running|Completed' || true
kubectl top nodes
df -h /
```

## Weekly

- [ ] Review Dependabot PRs and merge safe updates after CI.
- [ ] Review the scheduled security scan results (Trivy, Checkov, gitleaks).
- [ ] Check certificate expiry (cert-manager renews at ~30 days remaining).
- [ ] Check Prometheus retention/disk and the agent PVC usage.
- [ ] Review audit logs for unusual agent activity.
- [ ] Confirm backups ran and the snapshot is readable.

```bash
kubectl get certificates -A
kubectl -n monitoring exec sts/prometheus-kube-prometheus-stack-prometheus -- \
  df -h /prometheus 2>/dev/null || true
kubectl -n ai-agent exec deploy/ai-agent -- df -h /app/audit /app/incidents
```

## Monthly

- [ ] Patch the OS and reboot during a maintenance window.
- [ ] Review k3s and Helm chart versions; plan upgrades.
- [ ] Rehearse a restore on a scratch server.
- [ ] Rotate the GitHub and webhook tokens.
- [ ] Review RBAC and namespace exclusions.
- [ ] Prune old incident reports and audit logs.

## Health checks

| Check | Command | Healthy |
| --- | --- | --- |
| Node | `kubectl get nodes` | `Ready` |
| App | `kubectl -n demo-app rollout status deploy/demo-app-application` | success |
| Agent | `kubectl -n ai-agent rollout status deploy/ai-agent` | success |
| ArgoCD | `kubectl -n argocd get applications` | `Synced`/`Healthy` |
| Policies | `kubectl get validatingpolicies.policies.kyverno.io` | 8 present, ready |
| Certs | `kubectl get certificates -A` | `Ready=True` |
| Ingress | `kubectl -n demo-app get ingress` | address assigned |
| Public | `curl -fsS https://<domain>/health` | HTTP 200 |

## Capacity

The target node is 4 vCPU / 8 GB. Approximate requests:

| Namespace | CPU request | Memory request |
| --- | --- | --- |
| demo-app (2 replicas) | 200m | 256Mi |
| ai-agent | 100m | 128Mi |
| monitoring | ~400m | ~1Gi |
| argocd | ~250m | ~640Mi |
| kyverno | ~110m | ~320Mi |
| cert-manager | ~50m | ~160Mi |

Headroom is tight but workable. If the node is under pressure:

1. Reduce Prometheus retention or replicas.
2. Reduce ArgoCD repo-server/controller resources.
3. Disable unused Kyverno controllers (cleanup) if not needed.
4. Do not remove resource limits; fix the workload instead.

## Logs

- App/agent logs: `kubectl logs`.
- ArgoCD: `kubectl -n argocd logs deploy/argocd-server`,
  `deploy/argocd-repo-server`, `deploy/argocd-application-controller`.
- Kyverno: `kubectl -n kyverno logs deploy/kyverno-admission-controller`.
- cert-manager: `kubectl -n cert-manager logs deploy/cert-manager`.
- Node: `journalctl -u k3s -u k3s-agent`.

Container logs are not shipped off-node. Use the diagnostic bundle before
restarting a failing pod.

## Upgrades

### OS

```bash
sudo apt-get update && sudo apt-get upgrade -y
sudo reboot
```

### k3s

Read the release notes, then:

```bash
curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION=<version> sh -
kubectl get nodes
```

Keep the kubeconfig and etcd snapshot before upgrading.

### Helm charts

Update the chart version in the relevant Application or bootstrap script, open a
PR, let CI validate, and sync. Never `helm upgrade` an ArgoCD-managed release by
hand unless it is a declared break-glass action.

### Application images

Tag a release. The publish workflow opens the digest-pin PR. Review and merge.

## Certificate renewal

cert-manager renews automatically. If a certificate is stuck:

```bash
kubectl -n demo-app describe certificate demo-api-tls
kubectl -n demo-app get order,challenge
kubectl -n cert-manager logs deploy/cert-manager --tail=100
```

Common causes: DNS not pointing at the server, Cloudflare proxy interfering with
HTTP-01, port 80 blocked, or the issuer email is a placeholder.

## Secret rotation

```bash
# GitHub token and/or webhook token
export AGENT_GITHUB_TOKEN=...
export AGENT_ALERT_WEBHOOK_TOKEN=...
./scripts/setup/create-agent-secret.sh
kubectl -n ai-agent rollout restart deploy/ai-agent
```

Update Alertmanager's webhook token at the same time, or webhook calls will 401.

## On-call checklist

- Access: SSH key, `kubectl`, ArgoCD tunnel, Grafana tunnel.
- Know where the runbooks and dashboards are.
- Know how to roll back via Git.
- Know how to collect diagnostics before restarting.
- Escalate SEV1 immediately; do not wait for the agent.

## Useful commands

```bash
# ArgoCD
kubectl -n argocd get applications
kubectl -n argocd describe application demo-app
kubectl -n argocd get events --sort-by=.lastTimestamp | tail

# Kyverno
kubectl get validatingpolicies.policies.kyverno.io
kubectl get policyreports -A
kubectl -n demo-app describe pod <pod> | grep -A3 'Events'

# Force a safe resync (does not change desired state)
kubectl -n argocd patch application demo-app --type merge \
  -p '{"operation":{"sync":{}}}'

# Diagnostics
./scripts/diagnostics/collect-diagnostics.sh
```
