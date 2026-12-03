#!/usr/bin/env bash
# Install Kyverno before the ArgoCD security-policies Application depends on it.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=../lib/common.sh
source "$ROOT/scripts/lib/common.sh"

require helm
require kubectl

KYVERNO_CHART_VERSION="${KYVERNO_CHART_VERSION:-3.10.0}"

helm repo add kyverno https://kyverno.github.io/kyverno/ --force-update
helm repo update kyverno
helm upgrade --install kyverno kyverno/kyverno \
  --namespace kyverno \
  --create-namespace \
  --version "$KYVERNO_CHART_VERSION" \
  -f "$ROOT/gitops/kyverno/values.yaml" \
  --wait --timeout 10m

kubectl get crd validatingpolicies.policies.kyverno.io >/dev/null \
  || die "ValidatingPolicy CRD is missing; Kyverno did not install correctly"

log "waiting for Kyverno controllers"
kubectl -n kyverno rollout status deploy/kyverno-admission-controller --timeout=300s
kubectl -n kyverno rollout status deploy/kyverno-background-controller --timeout=300s
kubectl -n kyverno rollout status deploy/kyverno-reports-controller --timeout=300s

log "Kyverno installed. Apply policies via the ArgoCD security-policies Application."
