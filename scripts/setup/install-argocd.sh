#!/usr/bin/env bash
# Install ArgoCD. The UI/API is ClusterIP-only; use an SSH tunnel.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=../lib/common.sh
source "$ROOT/scripts/lib/common.sh"

require helm
require kubectl

ARGOCD_CHART_VERSION="${ARGOCD_CHART_VERSION:-7.7.0}"

helm repo add argo https://argoproj.github.io/argo-helm --force-update
helm repo update argo
helm upgrade --install argocd argo/argo-cd \
  --namespace argocd \
  --create-namespace \
  --version "$ARGOCD_CHART_VERSION" \
  -f "$ROOT/gitops/argocd/values.yaml" \
  --wait --timeout 10m

kubectl -n argocd rollout status deploy/argocd-server --timeout=300s

cat >&2 <<'EOF'
ArgoCD is installed but not exposed publicly.

  UI/API tunnel:  kubectl -n argocd port-forward svc/argocd-server 8080:443
  Then open:      https://localhost:8080  (user: admin)

  Initial password (never echo it into logs):
    kubectl -n argocd get secret argocd-initial-admin-secret \
      -o jsonpath='{.data.password}' | base64 -d

Change the admin password after first login and delete the initial secret.
Next: ./scripts/deploy/bootstrap-gitops.sh
EOF
