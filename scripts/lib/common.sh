#!/usr/bin/env bash
# Shared helpers for platform scripts. Source, do not execute.
set -euo pipefail

log() { printf '[%s] %s\n' "$(date -u +%H:%M:%SZ)" "$*" >&2; }
warn() { printf '[%s] WARNING: %s\n' "$(date -u +%H:%M:%SZ)" "$*" >&2; }
die() { printf '[%s] ERROR: %s\n' "$(date -u +%H:%M:%SZ)" "$*" >&2; exit 1; }

require() {
  command -v "$1" >/dev/null 2>&1 || die "required command not found: $1"
}

require_cluster() {
  require kubectl
  kubectl cluster-info >/dev/null 2>&1 || die "kubectl cannot reach a cluster (check KUBECONFIG)"
}

repo_root() {
  cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd
}

confirm() {
  local prompt="${1:-Continue?} [y/N] "
  local answer
  read -r -p "$prompt" answer
  [[ "$answer" == "y" || "$answer" == "Y" ]]
}

# Redact common credential shapes from text on stdin.
redact() {
  sed -E \
    -e 's/(gh[pousr]_[A-Za-z0-9_]{20,})/[REDACTED_GITHUB_TOKEN]/g' \
    -e 's/(sk-[A-Za-z0-9_-]{16,})/[REDACTED_API_KEY]/g' \
    -e 's/((token|password|secret|api[_-]?key)[[:space:]]*[:=][[:space:]]*)[^[:space:]]+/\1[REDACTED]/Ig'
}
