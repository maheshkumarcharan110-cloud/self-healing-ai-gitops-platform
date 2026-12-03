#!/usr/bin/env bash
# Apply the ArgoCD root Application (app-of-apps). Git is the only desired state.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=../lib/common.sh
source "$ROOT/scripts/lib/common.sh"

require_cluster
kubectl -n argocd get deploy argocd-server >/dev/null \
  || die "ArgoCD is not installed; run scripts/setup/install-argocd.sh first"

log "applying root Application"
kubectl apply -f "$ROOT/gitops/argocd/app-of-apps.yaml"

log "waiting for child Applications to appear (up to 5 minutes)"
for _ in $(seq 1 60); do
  count="$(kubectl -n argocd get applications --no-headers 2>/dev/null | wc -l | tr -d ' ')"
  if [[ "$count" -ge 7 ]]; then
    break
  fi
  sleep 5
done

kubectl -n argocd get applications \
  -o custom-columns='NAME:.metadata.name,SYNC:.status.sync.status,HEALTH:.status.health.status' \
  || die "could not list Applications"

cat >&2 <<'EOF'

ArgoCD will reconcile the child Applications. Watch progress with:
  kubectl -n argocd get applications -w

If an Application reports Unknown/OutOfSync, inspect it with:
  kubectl -n argocd describe application <name>
  kubectl -n argocd logs deploy/argocd-repo-server --tail=100
EOF
