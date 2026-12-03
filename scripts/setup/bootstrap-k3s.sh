#!/usr/bin/env bash
# Install a single-node k3s server on Ubuntu/Debian.
#
# Run on the fresh VPS as a sudo-capable user:
#   PUBLIC_IP=203.0.113.10 ./scripts/setup/bootstrap-k3s.sh
#
# K3S_VERSION is pinned; override only to test an upgrade deliberately.
set -euo pipefail

K3S_VERSION="${K3S_VERSION:-v1.31.4+k3s1}"
PUBLIC_IP="${PUBLIC_IP:-}"

if [[ ${EUID} -ne 0 ]]; then
  exec sudo --preserve-env=K3S_VERSION,PUBLIC_IP "$0" "$@"
fi

log() { printf '[bootstrap-k3s] %s\n' "$*" >&2; }

export DEBIAN_FRONTEND=noninteractive
if command -v apt-get >/dev/null 2>&1; then
  apt-get update -y
  apt-get install -y --no-install-recommends ca-certificates curl
fi

args=(server --write-kubeconfig-mode 600 --disable-cloud-controller)
if [[ -n "$PUBLIC_IP" ]]; then
  args+=(--tls-san "$PUBLIC_IP")
fi

log "installing k3s ${K3S_VERSION}"
curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="$K3S_VERSION" sh -s - "${args[@]}"

log "waiting for the node to become Ready"
k3s kubectl wait --for=condition=Ready node --all --timeout=180s

# Give the invoking user a private kubeconfig. The server URL stays 127.0.0.1;
# use an SSH tunnel for remote access instead of exposing the API server.
target_user="${SUDO_USER:-root}"
target_home="$(getent passwd "$target_user" | cut -d: -f6)"
target_group="$(id -gn "$target_user")"
install -d -m 0700 -o "$target_user" -g "$target_group" "$target_home/.kube"
install -m 0600 -o "$target_user" -g "$target_group" \
  /etc/rancher/k3s/k3s.yaml "$target_home/.kube/config"

log "k3s version: $(k3s --version | head -1)"
log "kubectl: sudo k3s kubectl get nodes  (or add $target_home/.kube/config to KUBECONFIG)"
log "next: ./scripts/setup/install-cert-manager.sh, then install-kyverno.sh, then install-argocd.sh"
