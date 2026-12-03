#!/usr/bin/env bash
# Install cert-manager and the Let's Encrypt ClusterIssuers.
# Requires DOMAIN_ADMIN_EMAIL to be set; never hardcode an address in Git.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=../lib/common.sh
source "$ROOT/scripts/lib/common.sh"

require helm
require kubectl
: "${DOMAIN_ADMIN_EMAIL:?set DOMAIN_ADMIN_EMAIL to a real address before running}"

CERT_MANAGER_VERSION="${CERT_MANAGER_VERSION:-v1.16.1}"

helm repo add jetstack https://charts.jetstack.io --force-update
helm repo update jetstack
helm upgrade --install cert-manager jetstack/cert-manager \
  --namespace cert-manager \
  --create-namespace \
  --version "$CERT_MANAGER_VERSION" \
  -f "$ROOT/gitops/cert-manager/values.yaml" \
  --wait --timeout 5m

tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
sed "s/platform@example.invalid/${DOMAIN_ADMIN_EMAIL}/g" \
  "$ROOT/kubernetes/networking/cluster-issuer.yaml" > "$tmp"
kubectl apply -f "$tmp"

log "waiting for ClusterIssuers to register with ACME"
kubectl wait --for=condition=Ready clusterissuer/letsencrypt-staging --timeout=120s \
  || warn "staging issuer not Ready yet; check DNS/network and retry"
kubectl wait --for=condition=Ready clusterissuer/letsencrypt-prod --timeout=120s \
  || warn "prod issuer not Ready yet; check DNS/network and retry"

log "cert-manager installed. Verify: kubectl get clusterissuers"
