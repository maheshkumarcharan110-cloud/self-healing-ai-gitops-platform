#!/usr/bin/env bash
# Read-only platform validation. Exits non-zero if any hard check fails.
# Optional: APP_URL=https://app.example.com ./scripts/validation/validate-platform.sh
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=../lib/common.sh
source "$ROOT/scripts/lib/common.sh"

require_cluster
require curl

failures=0
pass() { printf 'PASS  %s\n' "$*"; }
fail() { printf 'FAIL  %s\n' "$*"; failures=$((failures + 1)); }
skip() { printf 'SKIP  %s\n' "$*"; }

check_rollout() {
  local namespace="$1" name="$2"
  if kubectl -n "$namespace" rollout status "deploy/$name" --timeout=60s >/dev/null 2>&1; then
    pass "deployment $namespace/$name is available"
  else
    fail "deployment $namespace/$name is not available"
  fi
}

log "checking nodes"
not_ready="$(kubectl get nodes --no-headers | awk '$2 != "Ready" {print $1}')"
if [[ -z "$not_ready" ]]; then
  pass "all nodes Ready"
else
  fail "nodes not Ready: $not_ready"
fi

log "checking namespaces"
for ns in demo-app ai-agent monitoring argocd cert-manager kyverno; do
  if kubectl get namespace "$ns" >/dev/null 2>&1; then
    pass "namespace $ns exists"
  else
    fail "namespace $ns is missing"
  fi
done

log "checking workloads"
check_rollout demo-app demo-app-application
check_rollout ai-agent ai-agent
check_rollout argocd argocd-server
check_rollout monitoring kube-prometheus-stack-operator
check_rollout monitoring kube-prometheus-stack-prometheus
check_rollout kyverno kyverno-admission-controller

log "checking ArgoCD Applications"
if kubectl -n argocd get applications >/dev/null 2>&1; then
  while read -r name sync health; do
    [[ -z "$name" ]] && continue
    if [[ "$sync" == "Synced" && "$health" == "Healthy" ]]; then
      pass "application $name is Synced/Healthy"
    else
      fail "application $name is $sync/$health"
    fi
  done < <(kubectl -n argocd get applications \
    -o jsonpath='{range .items[*]}{.metadata.name}{" "}{.status.sync.status}{" "}{.status.health.status}{"\n"}{end}')
else
  fail "no ArgoCD Applications found"
fi

log "checking Kyverno policies"
if kubectl get validatingpolicies.policies.kyverno.io >/dev/null 2>&1; then
  total="$(kubectl get validatingpolicies.policies.kyverno.io --no-headers 2>/dev/null | wc -l | tr -d ' ')"
  if [[ "$total" -ge 8 ]]; then
    pass "$total ValidatingPolicies present"
  else
    fail "expected at least 8 ValidatingPolicies, found $total"
  fi
else
  fail "ValidatingPolicy CRD is missing (Kyverno not installed)"
fi

log "checking certificate issuers"
for issuer in letsencrypt-staging letsencrypt-prod; do
  ready="$(kubectl get clusterissuer "$issuer" -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}' 2>/dev/null || true)"
  if [[ "$ready" == "True" ]]; then
    pass "ClusterIssuer $issuer Ready"
  else
    skip "ClusterIssuer $issuer not Ready (expected until a real domain/email is configured)"
  fi
done

log "checking the demo app health endpoint from inside its pod"
pod="$(kubectl -n demo-app get pods -l app.kubernetes.io/instance=demo-app \
  -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true)"
if [[ -n "$pod" ]]; then
  if kubectl -n demo-app exec "$pod" -- python -c \
    'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=5).read()' \
    >/dev/null 2>&1; then
    pass "in-pod /health succeeded on $pod"
  else
    fail "in-pod /health failed on $pod"
  fi
else
  fail "no demo-app pod found"
fi

if [[ -n "${APP_URL:-}" ]]; then
  log "checking public endpoint $APP_URL"
  if curl -fsS --max-time 15 "$APP_URL/health" >/dev/null 2>&1; then
    pass "public /health via $APP_URL"
  else
    fail "public /health failed via $APP_URL"
  fi
else
  skip "APP_URL not set; public HTTPS not checked"
fi

printf '\n%s\n' "----------------------------------------"
if [[ "$failures" -eq 0 ]]; then
  printf 'Validation passed.\n'
  exit 0
fi
printf 'Validation failed: %s check(s) failed.\n' "$failures"
exit 1
