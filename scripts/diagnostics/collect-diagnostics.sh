#!/usr/bin/env bash
# Collect a redacted diagnostic bundle for an incident. Never dumps Secret data.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=../lib/common.sh
source "$ROOT/scripts/lib/common.sh"

require_cluster
umask 077

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
OUTDIR="${OUTDIR:-$HOME/incident-diagnostics/$stamp}"
mkdir -p "$OUTDIR"

run() {
  local name="$1"
  shift
  "$@" >"$OUTDIR/$name.txt" 2>&1 || printf 'command failed: %s\n' "$*" >>"$OUTDIR/$name.txt"
}

log "collecting cluster state into $OUTDIR"
run versions bash -c 'kubectl version -o yaml 2>/dev/null; echo; helm version 2>/dev/null || true'
run nodes kubectl get nodes -o wide
run namespaces kubectl get namespaces
run all-resources kubectl get all --all-namespaces
run events kubectl get events --all-namespaces --sort-by=.lastTimestamp
run argo-apps kubectl -n argocd get applications -o yaml
run argo-app-health kubectl -n argocd get applications \
  -o custom-columns='NAME:.metadata.name,SYNC:.status.sync.status,HEALTH:.status.health.status,MESSAGE:.status.conditions[0].message'
run validations kubectl get validatingpolicies.policies.kyverno.io -o wide
run policy-reports kubectl get policyreports --all-namespaces 2>/dev/null
run certificates kubectl get certificates,clusterissuers --all-namespaces 2>/dev/null
run ingress kubectl get ingress --all-namespaces
run helm-releases helm list --all-namespaces
run crds kubectl get crds
run secret-names kubectl get secrets --all-namespaces -o custom-columns='NAMESPACE:.metadata.namespace,NAME:.metadata.name,TYPE:.type'

log "collecting logs from failing pods"
failing="$(kubectl get pods --all-namespaces --no-headers 2>/dev/null \
  | awk '$4 != "Running" && $4 != "Completed" {print $1 "/" $2}')"
while IFS= read -r pod; do
  [[ -z "$pod" ]] && continue
  ns="${pod%%/*}"
  name="${pod##*/}"
  run "describe-${ns}-${name}" kubectl -n "$ns" describe pod "$name"
  kubectl -n "$ns" logs "$name" --all-containers --tail=300 2>&1 | redact \
    >"$OUTDIR/logs-${ns}-${name}.txt" || true
done <<< "$failing"

log "collecting recent demo-app and agent logs"
for target in "demo-app deploy/demo-app-application" "ai-agent deploy/ai-agent"; do
  ns="${target%% *}"
  workload="${target##* }"
  kubectl -n "$ns" logs "$workload" --all-containers --tail=300 2>&1 | redact \
    >"$OUTDIR/logs-${ns}-$(basename "$workload").txt" || true
done

bundle="$OUTDIR.tar.gz"
tar -czf "$bundle" -C "$(dirname "$OUTDIR")" "$(basename "$OUTDIR")"
log "bundle written: $bundle"
log "review before sharing; logs are redacted but may still contain sensitive metadata"
