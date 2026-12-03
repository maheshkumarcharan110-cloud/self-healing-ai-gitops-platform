#!/usr/bin/env bash
# Inject a demo fault into the live demo app, or restore it.
#
# THIS IS A DEMO-ONLY TOOL. It temporarily disables ArgoCD auto-sync and changes
# the live Deployment, which is deliberately outside the GitOps flow. Use it only
# on a throwaway/demo cluster, never against real production traffic.
#
#   ./scripts/diagnostics/inject-fault.sh --fault readiness_fail
#   ./scripts/diagnostics/inject-fault.sh --restore
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=../lib/common.sh
source "$ROOT/scripts/lib/common.sh"

require_cluster
require kubectl

APP_NAME="${APP_NAME:-demo-app}"
NAMESPACE="${NAMESPACE:-demo-app}"
FAULT=""
RESTORE=0
ASSUME_YES=0

usage() {
  cat >&2 <<'EOF'
Usage: inject-fault.sh --fault <mode> [--yes] | --restore [--yes]

Modes: none | startup_crash | readiness_fail | liveness_fail | error_5xx | memory_leak
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --fault) FAULT="${2:-}"; shift 2 ;;
    --restore) RESTORE=1; shift ;;
    --yes|-y) ASSUME_YES=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage; die "unknown argument: $1" ;;
  esac
done

deployment="$(kubectl -n "$NAMESPACE" get deploy -l app.kubernetes.io/instance="$APP_NAME" \
  -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true)"
[[ -n "$deployment" ]] || die "demo deployment not found in namespace $NAMESPACE"
kubectl -n argocd get application "$APP_NAME" >/dev/null \
  || die "ArgoCD Application $APP_NAME not found"

cat >&2 <<EOF
=== DEMO FAULT INJECTION ======================================================
Target: $NAMESPACE/deployment/$deployment
This temporarily suspends ArgoCD auto-sync and mutates the live Deployment.
Git remains the source of truth; restore re-enables auto-sync and reconciles.
==============================================================================
EOF

if [[ "$ASSUME_YES" -ne 1 ]]; then
  confirm "Proceed?" || die "aborted"
fi

suspend_sync() {
  kubectl -n argocd patch application "$APP_NAME" --type merge \
    -p '{"spec":{"syncPolicy":{"automated":null}}}' >/dev/null
  log "ArgoCD auto-sync suspended for $APP_NAME"
}

restore_sync() {
  kubectl -n argocd patch application "$APP_NAME" --type merge \
    -p '{"spec":{"syncPolicy":{"automated":{"prune":false,"selfHeal":true}}}}' >/dev/null
  log "ArgoCD auto-sync re-enabled for $APP_NAME"
}

if [[ "$RESTORE" -eq 1 ]]; then
  kubectl -n "$NAMESPACE" set env "deployment/$deployment" \
    APP_DEMO_MODE=false APP_FAULT_MODE=none >/dev/null
  restore_sync
  log "fault flags cleared; ArgoCD will reconcile the Deployment shortly"
  kubectl -n "$NAMESPACE" rollout status "deployment/$deployment" --timeout=180s
  exit 0
fi

case "$FAULT" in
  startup_crash|readiness_fail|liveness_fail|error_5xx|memory_leak) ;;
  none)
    kubectl -n "$NAMESPACE" set env "deployment/$deployment" \
      APP_DEMO_MODE=false APP_FAULT_MODE=none >/dev/null
    restore_sync
    log "faults disabled"
    exit 0
    ;;
  *) usage; die "invalid --fault: ${FAULT:-<empty>}" ;;
esac

suspend_sync
kubectl -n "$NAMESPACE" set env "deployment/$deployment" \
  APP_DEMO_MODE=true \
  APP_FAULT_MODE="$FAULT" \
  APP_FAULT_AFTER_REQUESTS="${APP_FAULT_AFTER_REQUESTS:-5}" \
  APP_MEMORY_LEAK_MB_PER_TICK="${APP_MEMORY_LEAK_MB_PER_TICK:-8}" >/dev/null

kubectl -n "$NAMESPACE" rollout status "deployment/$deployment" --timeout=180s || true

cat >&2 <<EOF

Fault injected: $FAULT
Watch the incident:
  kubectl -n $NAMESPACE get pods -w
  kubectl -n ai-agent logs deploy/ai-agent -f
  kubectl -n argocd get applications

The agent opens a reviewed pull request; it never merges it.
Restore when finished:
  $0 --restore
EOF
