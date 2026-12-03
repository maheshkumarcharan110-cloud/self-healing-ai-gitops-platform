# Backup and recovery

## What must be backed up

| Asset | Location | Backup method | Criticality |
| --- | --- | --- | --- |
| Desired state | GitHub repository | Git remote + local clone | Critical |
| k3s datastore | `/var/lib/rancher/k3s/server/db/` (SQLite by default) | Node snapshot or file copy | Critical |
| k3s TLS material | `/var/lib/rancher/k3s/server/tls/` | Encrypted file copy | Critical |
| Kubernetes Secrets | Datastore snapshot | Included in datastore; also recreate from a password manager | Critical |
| Agent audit/reports | `/app/audit`, `/app/incidents` PVC | `kubectl cp` or a backup job | Important |
| Prometheus metrics | emptyDir by default | Not durable; export only if required | Optional |
| Grafana dashboards | ConfigMap in Git | Git | Important |
| ArgoCD config | Git + Helm values | Git | Important |

**Git is the primary backup of desired state.** The datastore snapshot is only
needed to avoid re-bootstrapping; the cluster can be rebuilt from Git, scripts, and
the out-of-band secrets.

## k3s datastore

The bootstrap script installs a single server **without** `--cluster-init`, so k3s
uses the default SQLite datastore, not embedded etcd. Back up the datastore
directory, not `k3s etcd-snapshot`.

### Snapshot the datastore

```bash
sudo systemctl stop k3s
sudo tar -czf /root/k3s-db-$(date -u +%Y%m%dT%H%M%SZ).tar.gz \
  -C /var/lib/rancher/k3s/server db tls
sudo systemctl start k3s
```

The archive contains Secrets and private keys. Encrypt it before copying it off
the server, for example with `age` or `gpg`, and store it in a location with
restricted access. Never commit it.

### Restore the datastore

On the same or a replacement server with the **same k3s version**:

```bash
sudo systemctl stop k3s
sudo mv /var/lib/rancher/k3s/server/db /var/lib/rancher/k3s/server/db.broken
sudo mv /var/lib/rancher/k3s/server/tls /var/lib/rancher/k3s/server/tls.broken
sudo tar -xzf /root/k3s-db-<timestamp>.tar.gz -C /var/lib/rancher/k3s/server
sudo systemctl start k3s
sudo k3s kubectl get nodes
```

If you later switch to embedded etcd (`--cluster-init`), use the documented
`k3s etcd-snapshot` and `--cluster-reset-restore-path` procedure instead. Do not
mix the two.

## Agent PVC

The agent stores the audit log and Markdown reports on a `local-path` PVC. Copy
them before replacing the node:

```bash
kubectl -n ai-agent exec deploy/ai-agent -- \
  tar -czf - -C /app audit incidents > agent-data-$(date -u +%Y%m%d).tar.gz
```

Restore into a fresh pod:

```bash
kubectl -n ai-agent exec -i deploy/ai-agent -- \
  tar -xzf - -C /app < agent-data-<date>.tar.gz
```

`local-path` volumes are node-local. They do not survive node loss unless the disk
is preserved. Export reports regularly if they matter.

## Secrets

Kubernetes Secrets are in the datastore snapshots, but also keep recoverable copies
in a password manager:

- `ai-agent-secrets`: GitHub token, optional LLM key, webhook token.
- ArgoCD admin password (after changing it).
- Grafana admin password.

Never store these in Git. Recreate the agent secret with
`scripts/setup/create-agent-secret.sh`.

## Rebuild from zero

This is the expected disaster-recovery path because Git is the source of truth.

1. Provision a new server and harden SSH.
2. Point DNS at the new IP.
3. Install k3s with `scripts/setup/bootstrap-k3s.sh`.
4. Install cert-manager, Kyverno, and ArgoCD with the setup scripts.
5. Recreate `ai-agent-secrets`.
6. Apply the root Application: `scripts/deploy/bootstrap-gitops.sh`.
7. Wait for all Applications to be `Synced`/`Healthy`.
8. Confirm the images are digest-pinned and pullable.
9. Run `scripts/validation/validate-platform.sh`.
10. Restore agent audit/reports if available.

Expected time: 30-60 minutes with a working domain and published images.

## Restore drills

- **Quarterly:** restore the datastore tarball to a scratch server and confirm the
  node and workloads return.
- **Quarterly:** rebuild from Git only (no datastore) and confirm the platform
  converges.
- **After any chart or k3s upgrade:** take a fresh snapshot and confirm it is
  readable.

Record the drill date and result in the operations log. An untested backup is a
hypothesis, not a backup.

## Retention

| Asset | Suggested retention |
| --- | --- |
| Datastore snapshots | 7 daily + 4 weekly |
| Agent audit/reports | 90 days, then archive |
| Prometheus | 7 days / 8 GB |
| Git history | Forever |
| Encrypted off-site copies | 30-90 days |

## Security

- Encrypt snapshots at rest and in transit. They contain cluster Secrets.
- Restrict access to the backup bucket/account.
- Test restores in an isolated network.
- Delete backups when decommissioning the server.
- Do not paste snapshot contents or secret values into tickets or chat.
