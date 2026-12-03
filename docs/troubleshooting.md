# Troubleshooting

Start with the symptom, then follow the matching section. Collect diagnostics
before restarting anything:

```bash
./scripts/diagnostics/collect-diagnostics.sh
```

## Quick reference

| Symptom | Likely cause | First check |
| --- | --- | --- |
| `ImagePullBackOff` | Wrong digest, private GHCR package, or no pull secret | `kubectl -n demo-app describe pod <pod>` |
| `CrashLoopBackOff` | App config, missing dependency, or fault injection | `kubectl -n demo-app logs <pod> --previous` |
| `CreateContainerConfigError` | Missing Secret/ConfigMap key | `kubectl -n ai-agent describe pod <pod>` |
| Pod `Pending` | Insufficient CPU/memory or PVC unbound | `kubectl describe pod`, `kubectl get pvc -A` |
| `OOMKilled` | Memory limit too low or a leak | `kubectl describe pod` (Last State) |
| ArgoCD `OutOfSync` | Live drift or a failed sync | `kubectl -n argocd describe application <name>` |
| Kyverno denies a pod | Manifest violates a policy | Read the admission message |
| Certificate not ready | DNS, port 80, or ACME challenge | `kubectl -n demo-app get order,challenge` |
| Agent webhook 401 | Token mismatch or missing secret | Compare Alertmanager and `ai-agent-secrets` |
| Agent opens no PR | Dry-run, missing token, or validator rejection | Agent logs + report |
| `no space left on device` | Prometheus/agent PVC or image garbage | `df -h`, `kubectl top node` |

## ImagePullBackOff

```bash
kubectl -n demo-app describe pod <pod> | sed -n '/Events/,$p'
kubectl -n demo-app get deploy demo-app-application -o jsonpath='{.spec.template.spec.containers[0].image}'
```

Causes:

- The digest in `gitops/environments/production/app-values.yaml` is wrong or the
  publish workflow has not run.
- The GHCR package is private and the namespace has no image pull secret.
- The image tag is mutable or missing.

Fix: merge the correct digest PR, or make the GHCR package public. Do not switch
to `:latest`; Kyverno will reject it.

## CrashLoopBackOff

```bash
kubectl -n demo-app logs <pod> --previous --tail=200
kubectl -n demo-app describe pod <pod> | sed -n '/Events/,$p'
kubectl -n demo-app get deploy demo-app-application -o yaml | grep -A20 'env:'
```

If `APP_FAULT_MODE` is not `none` and `APP_DEMO_MODE` is `true`, a demo fault is
active. Restore:

```bash
./scripts/diagnostics/inject-fault.sh --restore
```

Otherwise inspect the app logs; the JSON log includes the request ID and exception.

## Agent `CreateContainerConfigError`

The deployment references `ai-agent-secrets`. Missing keys cause the kubelet to
refuse to start the container.

```bash
kubectl -n ai-agent get secret ai-agent-secrets -o jsonpath='{.data}' | tr ',' '\n'
kubectl -n ai-agent describe pod <pod> | sed -n '/Events/,$p'
```

Recreate it with `scripts/setup/create-agent-secret.sh`. Never print the values.

## Pod Pending

```bash
kubectl -n <ns> describe pod <pod> | sed -n '/Events/,$p'
kubectl describe node | grep -A5 'Allocated resources'
kubectl get pvc -A
```

The single node may be out of CPU/memory. Reduce requests (not limits) or scale
down a non-critical component. If a PVC is `Pending`, check the `local-path`
provisioner pod in `kube-system`.

## OOMKilled

```bash
kubectl -n demo-app describe pod <pod> | grep -A5 'Last State'
```

If the app has a real leak, the agent may propose a higher memory limit. A limit
increase is a mitigation, not a fix; investigate the leak. The `memory_leak` demo
fault is expected to OOM.

## ArgoCD OutOfSync or Degraded

```bash
kubectl -n argocd get applications
kubectl -n argocd describe application demo-app
kubectl -n argocd logs deploy/argocd-application-controller --tail=100
kubectl -n argocd logs deploy/argocd-repo-server --tail=100
```

- `OutOfSync` with `selfHeal` on usually means someone changed the live resource.
  Let ArgoCD reconcile; if it keeps drifting, find the writer.
- `ComparisonError` often means the repo path or values file is wrong.
- `SyncFailed` can be a Kyverno denial, an immutable field, or a CRD ordering
  issue. Read the sync result message.

Do not delete the Application to "fix" it; that can orphan resources.

## Kyverno denies a pod

The admission message names the policy and the reason. Example:

```
Policy disallow-latest-tag failed: The mutable ':latest' image tag is forbidden.
```

Fix the manifest. Do not add the namespace to the exclusion list to bypass a
policy. To test a policy change locally:

```bash
make policy-test
```

If a platform component is blocked, confirm it runs in an excluded namespace. The
exclusions are intentional and narrow.

## Certificate not issued

```bash
kubectl -n demo-app get certificate,order,challenge
kubectl -n demo-app describe certificate demo-api-tls
kubectl -n cert-manager logs deploy/cert-manager --tail=100
```

Check:

- DNS `A`/`AAAA` points at the server.
- Port 80 is open and reaches Traefik.
- Cloudflare proxy is off for the first issuance (HTTP-01).
- The `ClusterIssuer` is `Ready`; a placeholder email prevents registration.
- The ingress class is `traefik`.

For a stuck challenge, delete the `Order`/`Challenge` and let cert-manager retry.
Do not delete the `Certificate` unless you are prepared to reissue.

## Agent webhook returns 401

`AGENT_WEBHOOK_AUTH_REQUIRED=true` and Alertmanager's bearer token does not match
`ai-agent-secrets` key `webhook-token`.

```bash
kubectl -n monitoring get secret alertmanager-kube-prometheus-stack-alertmanager \
  -o jsonpath='{.data.alertmanager\.yaml}' | base64 -d | grep -A3 'http_config'
```

Recreate the secret and restart both Alertmanager and the agent if needed. The
agent fails closed by design; do not disable authentication to "fix" it.

## Agent opens no PR

Check in order:

```bash
kubectl -n ai-agent logs deploy/ai-agent --tail=200
kubectl -n ai-agent exec deploy/ai-agent -- ls -lt /app/incidents | head
kubectl -n ai-agent exec deploy/ai-agent -- tail -20 /app/audit/incidents.jsonl
```

Common causes:

- `AGENT_DRY_RUN=true` (intentional in non-production).
- The GitHub token is missing, expired, or lacks contents/PR permissions.
- The repository or base branch is wrong.
- The validator rejected the proposal (see the report; a manual-review outcome is
  valid).
- Deduplication suppressed a repeat incident within the TTL.

## Agent cannot reach the API or GitHub

```bash
kubectl -n ai-agent exec deploy/ai-agent -- \
  python -c 'import urllib.request; print(urllib.request.urlopen("https://api.github.com", timeout=5).status)'
kubectl -n ai-agent get networkpolicy -o yaml
```

The NetworkPolicy allows DNS, the Kubernetes API, and HTTPS. If you changed it,
restore the chart defaults.

## Disk pressure

```bash
df -h /
kubectl -n monitoring exec sts/prometheus-kube-prometheus-stack-prometheus -- df -h /prometheus
kubectl -n ai-agent exec deploy/ai-agent -- df -h /app
kubectl get events -A --field-selector reason=Evicted
```

Actions:

- Lower Prometheus `retentionSize`/`retention`.
- Prune old incident reports and audit logs.
- Remove unused images: `crictl rmi --prune` on the node.
- Add a volume before increasing retention.

## k3s API unreachable

```bash
sudo systemctl status k3s
sudo journalctl -u k3s -n 200 --no-pager
sudo k3s kubectl get nodes
```

If the API is down, the workloads may still be running. Restore the control plane
first; do not rebuild the node until you have collected logs and, if possible, an
etcd snapshot.

## GHCR image is private

Public repositories can still produce private packages. Either make the package
public in GitHub package settings, or create an image pull secret and reference it
in the chart values. The demo default assumes public images.

## Reset a broken demo

```bash
./scripts/diagnostics/inject-fault.sh --restore
kubectl -n argocd patch application demo-app --type merge \
  -p '{"operation":{"sync":{}}}'
kubectl -n demo-app rollout status deploy/demo-app-application
```

If the Application is unhealthy beyond repair, revert the last commit on `main`.
