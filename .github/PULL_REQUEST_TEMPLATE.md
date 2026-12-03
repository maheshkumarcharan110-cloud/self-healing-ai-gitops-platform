## What changed

<!-- One or two sentences. Link the issue or incident. -->

## Why

<!-- User impact, incident ID, or risk being addressed. -->

## How it was validated

- [ ] `make test` (app + agent)
- [ ] `make manifests` (helm lint, render, kubeconform)
- [ ] `make policy-test` (Kyverno)
- [ ] `make security` (Trivy, hadolint, gitleaks, Checkov)
- [ ] Tested against a live cluster (describe environment) or N/A

## Safety checklist

- [ ] No secrets, tokens, kubeconfigs, or private keys are included.
- [ ] Images remain pinned by digest or an immutable tag (never `latest`).
- [ ] Workloads still satisfy the Kyverno policies (non-root, limits, read-only rootfs, seccomp, approved registry).
- [ ] The AI agent did not merge this PR; a human reviewed it.
- [ ] Rollback path is documented.

## Rollback

<!-- Revert this PR, or describe the exact git revert / values change. -->
