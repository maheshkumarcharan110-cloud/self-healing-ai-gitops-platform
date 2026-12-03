# Incident response

## Severity

| Severity | Definition | Response |
| --- | --- | --- |
| SEV1 | Public app down or data/security compromised | Page immediately; all hands; status updates every 15 min |
| SEV2 | Degraded availability or a failing critical dependency | Page on-call; updates every 30 min |
| SEV3 | Single replica degraded, non-critical alert, or capacity warning | Ticket; next business day |
| SEV4 | Cosmetic or informational | Backlog |

## Detection paths

1. Prometheus alert rules in `monitoring/manifests/prometheus-rules.yaml`.
2. Alertmanager sends to the agent webhook and (optionally) email/Slack.
3. ArgoCD health degradation.
4. A user report or synthetic check.

Alerts should include `namespace`, `pod`, `deployment`, `severity`, and a runbook
URL. The agent maps alert names to incident types.

## First 10 minutes

1. **Acknowledge** the alert and open an incident channel.
2. **Assess impact:** is the public endpoint failing? Check:
   ```bash
   curl -sS -o /dev/null -w '%{http_code}\n' https://<domain>/health
   kubectl -n demo-app get pods -o wide
   kubectl -n demo-app get events --sort-by=.lastTimestamp | tail -30
   ```
3. **Check the agent:** did it receive the webhook and produce a report?
   ```bash
   kubectl -n ai-agent logs deploy/ai-agent --tail=100
   kubectl -n ai-agent exec deploy/ai-agent -- ls -l /app/incidents | tail
   ```
4. **Do not mutate the cluster manually** unless it is a declared break-glass
   action. Manual changes will be reverted by ArgoCD `selfHeal`.
5. If the agent opened a PR, review the evidence and diff. Merge only if it is
   correct and CI is green.

## Agent-assisted flow

```mermaid
flowchart TD
  alert[Alert fires] --> hook[Agent webhook authenticated]
  hook --> collect[Collect K8s + Prometheus + Git evidence]
  collect --> diag[Diagnose]
  diag --> known{Known signature?}
  known -->|yes| template[Deterministic remediation]
  known -->|no| llm{LLM configured?}
  llm -->|yes| proposal[Bounded LLM proposal]
  llm -->|no| manual[Manual-review report]
  template --> validate[Hard validator]
  proposal --> validate
  validate -->|rejected| manual
  validate -->|accepted| pr[Open PR with evidence and rollback]
  pr --> human[Human review]
  human -->|merge| argo[ArgoCD sync]
  human -->|reject| manual
  manual --> oncall[On-call investigates]
```

A manual-review outcome is a valid result. The agent is not required to fix
everything.

## Human approval rules

- The agent never merges its own PR.
- The reviewer must confirm the diagnosis matches the evidence, not just that CI
  is green.
- Reject any PR that weakens security controls, changes image registries, or
  touches files outside the allowed paths.
- If the fix is a guess, prefer a manual investigation over merging.

## Break-glass procedure

Use only when the platform is down and a reviewed change cannot wait.

1. Announce the break-glass action in the incident channel.
2. Temporarily disable ArgoCD auto-sync for the affected Application:
   ```bash
   kubectl -n argocd patch application demo-app --type merge \
     -p '{"spec":{"syncPolicy":{"automated":null}}}'
   ```
3. Apply the minimum live change (for example, roll back a Deployment image).
4. Record the exact command, time, and reason.
5. Re-enable auto-sync as soon as possible; ArgoCD will reconcile to Git.
6. Open a PR that makes the emergency change permanent (or reverts it) within 24
   hours.

Break-glass actions are audited and reviewed in the postmortem.

## Rollback

- **Bad app change:** revert the commit on `main`; ArgoCD syncs.
- **Bad image:** restore the previous digest in production values; merge; sync.
- **Bad chart change:** `helm rollback` is not used for ArgoCD-managed releases;
  revert the Git commit instead.
- **Bootstrap component (ArgoCD/cert-manager/Kyverno):** `helm history` and
  `helm rollback` in the component namespace.

## Communication template

```
[SEVn] <service> incident
Impact: <who/what is affected>
Start: <UTC time>
Status: investigating | mitigated | resolved
Current action: <what we are doing>
Next update: <UTC time>
```

## Postmortem

Within 48 hours for SEV1/SEV2:

- Timeline with UTC timestamps.
- Root cause and contributing factors.
- What detection worked or failed.
- Did the agent help, hurt, or stay neutral?
- Action items with owners and due dates.
- Update alerts, runbooks, policies, and tests.

## Incident report locations

- Agent Markdown reports: `/app/incidents/<incident-id>.md` on the agent PVC.
- Audit log: `/app/audit/incidents.jsonl`.
- Diagnostic bundle: `scripts/diagnostics/collect-diagnostics.sh`.
- GitHub PR: linked from the report and the incident channel.

Copy reports off the PVC before it fills or before replacing the node.
