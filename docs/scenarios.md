# Demo scenarios

These scenarios prove the detect -> diagnose -> propose -> review -> reconcile
loop. They are **demo-only** and must run on a throwaway or clearly labelled demo
cluster.

> **Live scenarios are currently BLOCKED.** They require a deployed cluster,
> published images, and working alerting. The script exists and is syntax-checked,
> but it has not run against a real cluster.

## How injection works

`scripts/diagnostics/inject-fault.sh`:

1. Confirms the ArgoCD Application and demo Deployment exist.
2. Temporarily disables ArgoCD auto-sync for `demo-app`.
3. Sets `APP_DEMO_MODE=true` and `APP_FAULT_MODE=<mode>` on the live Deployment.
4. Leaves the fault active so Prometheus can detect it and the agent can respond.
5. On `--restore`, clears the flags, re-enables auto-sync, and lets ArgoCD
   reconcile back to Git.

This deliberately mutates a live resource for demonstration. It is not the
production remediation path. In production, the agent only proposes Git changes.

```bash
make scenario FAULT=readiness_fail
# ... observe ...
make scenario FAULT=none
```

Or directly:

```bash
./scripts/diagnostics/inject-fault.sh --fault readiness_fail --yes
./scripts/diagnostics/inject-fault.sh --restore --yes
```

## Available modes

| Mode | What happens | Expected signal | Agent diagnosis | Likely proposal | Reviewer action |
| --- | --- | --- | --- | --- | --- |
| `startup_crash` | App exits during startup | `CrashLoopBackOff`, `KubePodCrashLooping` | `crash_loop` | Relax the startup probe, or disable demo mode if it sees it in values | Reject if the logs show a real crash and the probe change is irrelevant; investigate the startup error |
| `readiness_fail` | `/ready` returns 503 | Pod `Running` but not `Ready`, `KubePodNotReady` | `readiness_failure` | Increase readiness `initialDelaySeconds`/`failureThreshold` | Merge if the app is slow to start; reject if a dependency is actually down |
| `liveness_fail` | `/health` fails | Restart loop, `KubePodNotReady` | `liveness_failure` | Relax liveness thresholds | Merge only if the probe is too aggressive; otherwise fix the hang |
| `error_5xx` | `/api/info` returns 500 | 5xx alert, error-rate panel | `http_5xx` | Manual review (no deterministic template; LLM disabled) | Investigate the failing path; the agent intentionally does not guess |
| `memory_leak` | Working set grows until OOM | `OOMKilled`, `KubeContainerOOMKilled` | `oom_killed` / `high_memory` | Raise memory limit by 1.5x (capped at 2 GiB) | Merge as a temporary mitigation; file a leak investigation |

The agent caps memory changes at 2 GiB and probe thresholds at safe bounds. It
never proposes removing limits or probes.

## Observing a scenario

```bash
# Terminal 1: pods
kubectl -n demo-app get pods -w

# Terminal 2: agent
kubectl -n ai-agent logs deploy/ai-agent -f

# Terminal 3: ArgoCD
kubectl -n argocd get applications -w

# Grafana (private)
kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80
```

Check the agent's report and audit trail:

```bash
kubectl -n ai-agent exec deploy/ai-agent -- ls -lt /app/incidents | head
kubectl -n ai-agent exec deploy/ai-agent -- tail -20 /app/audit/incidents.jsonl
```

Open the PR from the agent's report or the GitHub UI. Review:

- Does the diagnosis match the evidence?
- Is the change limited to the expected values file?
- Are security controls unchanged?
- Is the rollback clear?
- Is CI green?

Merge only if the answer is yes. A human rejection is a valid and expected
outcome, especially for `startup_crash` and `error_5xx`.

## Scenario 1: readiness failure

```bash
make scenario FAULT=readiness_fail
```

Expected:

1. Pods become `Running` but `0/1 Ready`.
2. `KubePodNotReady` fires after the configured `for` duration.
3. Alertmanager calls the agent webhook with a bearer token.
4. The agent collects pod status, events, logs, and metrics.
5. It diagnoses `readiness_failure` and proposes a readiness probe adjustment.
6. A PR appears with the values diff, risk, rollback, and validation steps.
7. A human reviews. If merged, ArgoCD syncs and pods become Ready.

Restore:

```bash
make scenario FAULT=none
```

## Scenario 2: liveness restart loop

```bash
make scenario FAULT=liveness_fail
```

Expected: repeated restarts, a liveness diagnosis, and a probe adjustment PR.
Watch the restart count and confirm the container is not actually hung before
merging.

## Scenario 3: memory leak / OOM

```bash
APP_MEMORY_LEAK_MB_PER_TICK=16 make scenario FAULT=memory_leak
```

Expected: memory climbs, the container is OOM-killed, and the agent proposes a
1.5x memory limit increase (capped at 2 GiB). This is a mitigation, not a fix. The
reviewer should pair it with a leak investigation.

## Scenario 4: HTTP 500s

```bash
make scenario FAULT=error_5xx
```

Expected: the error-rate alert fires. With `AGENT_LLM_PROVIDER=none`, the agent
produces a manual-review report instead of a speculative PR. This demonstrates
that the agent declines to guess. If an LLM is configured, its proposal still
passes the same validator.

## Scenario 5: startup crash

```bash
make scenario FAULT=startup_crash
```

Expected: `CrashLoopBackOff` and a `crash_loop` diagnosis. The deterministic
template relaxes the startup probe. If the logs show an immediate application
error, the reviewer should reject the probe change and fix the real cause. This is
an intentional example of human judgement overriding automation.

## Cleanup and reset

```bash
./scripts/diagnostics/inject-fault.sh --restore --yes
kubectl -n argocd patch application demo-app --type merge \
  -p '{"operation":{"sync":{}}}'
kubectl -n demo-app rollout status deploy/demo-app-application
```

Confirm:

- `APP_DEMO_MODE=false` and `APP_FAULT_MODE=none` in the live Deployment.
- ArgoCD auto-sync is re-enabled and the Application is `Synced`/`Healthy`.
- Pods are Ready with stable restart counts.

## Safety rules for scenarios

- Never run these against a cluster with real users.
- Always confirm auto-sync is restored afterwards.
- Do not merge an agent PR that weakens security or touches unexpected files.
- Capture a diagnostic bundle before deleting a failing pod.
- If a scenario leaves the app broken, revert the last commit on `main` and sync.
