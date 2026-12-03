#!/usr/bin/env bash
# Create the AI agent secret out-of-band. Values are read from the environment
# and never written to disk or echoed.
#
#   export AGENT_GITHUB_TOKEN=...           # required (fine-grained PAT: contents + pull requests)
#   export AGENT_LLM_API_KEY=...            # optional
#   export AGENT_ALERT_WEBHOOK_TOKEN=...    # required by the webhook endpoint
#   ./scripts/setup/create-agent-secret.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=../lib/common.sh
source "$ROOT/scripts/lib/common.sh"

require kubectl
require_cluster
: "${AGENT_GITHUB_TOKEN:?set AGENT_GITHUB_TOKEN}"

NAMESPACE="${AGENT_NAMESPACE:-ai-agent}"

kubectl create namespace "$NAMESPACE" --dry-run=client -o yaml | kubectl apply -f -

args=(--from-literal=github-token="$AGENT_GITHUB_TOKEN")
if [[ -n "${AGENT_LLM_API_KEY:-}" ]]; then
  args+=(--from-literal=llm-api-key="$AGENT_LLM_API_KEY")
fi
if [[ -n "${AGENT_ALERT_WEBHOOK_TOKEN:-}" ]]; then
  args+=(--from-literal=webhook-token="$AGENT_ALERT_WEBHOOK_TOKEN")
fi

kubectl -n "$NAMESPACE" create secret generic ai-agent-secrets \
  "${args[@]}" --dry-run=client -o yaml | kubectl apply -f -

unset AGENT_GITHUB_TOKEN AGENT_LLM_API_KEY AGENT_ALERT_WEBHOOK_TOKEN
log "secret ai-agent-secrets applied in namespace $NAMESPACE (values not printed)"
log "restart the agent to pick up changes: kubectl -n $NAMESPACE rollout restart deploy/ai-agent"
