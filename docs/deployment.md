# Deployment

This is the end-to-end deployment sequence after the server bootstrap in
[installation.md](installation.md). Nothing here creates cloud resources
automatically.

## 0. Preconditions

- [ ] The GitHub token used by `gh` has the `workflow` scope.
- [ ] The repository is public and pushed.
- [ ] CI is green on `main`.
- [ ] k3s, cert-manager, Kyverno, and ArgoCD are installed.
- [ ] The agent secret exists.
- [ ] The domain is confirmed and DNS points at the server.

If `gh auth status` does not list `workflow`, run:

```bash
gh auth refresh -s workflow
```

GitHub rejects any push that adds `.github/workflows/*` without that scope. This
is a hard blocker, not a warning.

## 1. Create and push the repository

```bash
# From the repository root. The parent /home/mahesh is a different repo: never
# use git add -A or git add . there.
git init
git add README.md LICENSE Makefile .gitignore .env.example .gitleaks.toml .hadolint.yaml
git add .github app ai-agent helm gitops kubernetes monitoring security scripts docs
git status --short
git commit -m "feat: self-healing AI GitOps platform"

gh repo create self-healing-ai-gitops-platform \
  --public \
  --source=. \
  --remote=origin \
  --push
```

Before the first push, confirm no secrets are staged:

```bash
gitleaks dir . --config .gitleaks.toml --redact
git diff --cached --name-only | grep -E '(\.env$|kubeconfig|\.pem$|\.key$)' && echo "STOP"
```

If the repository already exists, add it as `origin` and push explicitly:

```bash
git remote add origin https://github.com/maheshkumarcharan110-cloud/self-healing-ai-gitops-platform.git
git push -u origin main
```

## 2. Protect `main`

In GitHub settings:

- Require a pull request before merging.
- Require at least one approval.
- Require status checks: `CI` jobs (`App`, `Agent`, `Helm + Kubernetes + Kyverno`,
  `Security scans`, `Secret scan`, `Container build`).
- Dismiss stale approvals on new commits.
- Block force pushes and deletions.
- Do not allow the AI agent or `GITHUB_TOKEN` to bypass protections.

The publish workflow opens PRs; it never pushes to `main`.

## 3. Publish images

Tag a release:

```bash
git tag -a v1.0.0 -m "v1.0.0"
git push origin v1.0.0
```

The `Publish images` workflow:

1. Builds `ghcr.io/<owner>/self-healing-ai-gitops-platform/app` and `.../ai-agent`.
2. Adds SBOM and max provenance.
3. Pushes immutable semver and `sha-*` tags. It never pushes `latest`.
4. Opens a PR that pins `image.digest` (and the human-readable tag) in
   `gitops/environments/production/app-values.yaml` and `agent-values.yaml`.

Review the digest PR. Confirm CI is green and the digests match the workflow
outputs, then merge it. A human must merge; the workflow cannot.

> **CI on the digest PR:** pull requests opened with the default `GITHUB_TOKEN`
> do not trigger other workflows (GitHub prevents recursive runs). To get CI
> automatically, create a fine-grained `PR_TOKEN` repository secret with contents
> and pull-request write access. Without it, the PR is still created; a maintainer
> must close/reopen it or push an empty commit to trigger checks. Never give the
> token workflow-admin or merge permissions.

Manual publish (optional, for testing) is available through
`workflow_dispatch`. Prefer tags so the version is traceable.

## 4. Enable the agent

The agent is deployed by ArgoCD from `gitops/environments/production/agent-values.yaml`.
Production sets `AGENT_DRY_RUN: "false"` so it can open PRs, and
`AGENT_WEBHOOK_AUTH_REQUIRED: "true"`.

Create the secret before or immediately after the first sync:

```bash
./scripts/setup/create-agent-secret.sh
kubectl -n ai-agent rollout restart deploy/ai-agent
```

Verify:

```bash
kubectl -n ai-agent get pods
kubectl -n ai-agent logs deploy/ai-agent --tail=50
kubectl -n ai-agent port-forward svc/ai-agent 8080:8080 &
curl -s localhost:8080/healthz
curl -s localhost:8080/readyz
```

The webhook returns 401 without the bearer token. That is expected and is the
fail-closed behavior.

## 5. Enable the public ingress

Only after DNS is confirmed, update the production values in a reviewed PR:

```yaml
# gitops/environments/production/app-values.yaml
ingress:
  enabled: true
  host: app.example.com   # the real, confirmed domain
```

Commit, open a PR, get review, and merge. ArgoCD syncs the Ingress and the
Traefik middleware. cert-manager requests a certificate through HTTP-01.

Watch:

```bash
kubectl -n demo-app get ingress,certificate,order,challenge
kubectl -n demo-app describe certificate demo-api-tls
kubectl -n demo-app logs deploy/demo-app-application --tail=50
```

Verify HTTPS and headers:

```bash
curl -sS -D- https://app.example.com/health
curl -sS -D- http://app.example.com/ | head   # expect a 301/308 to HTTPS
```

Expected security headers include `Strict-Transport-Security`,
`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, and a restrictive
`Content-Security-Policy`.

## 6. Full validation

```bash
APP_URL=https://app.example.com ./scripts/validation/validate-platform.sh
```

Also confirm the private surfaces are not public:

```bash
# These should fail or time out from the internet:
curl -m 5 -sS https://argocd.example.com || true
curl -m 5 -sS https://grafana.example.com || true
```

Access them only through SSH tunnels:

```bash
kubectl -n argocd port-forward svc/argocd-server 8080:443
kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80
```

## 7. First incident

```bash
make scenario FAULT=readiness_fail
```

Watch:

```bash
kubectl -n demo-app get pods -w
kubectl -n ai-agent logs deploy/ai-agent -f
```

Expected: an alert fires, the agent collects evidence, writes a report, and opens
a PR with a bounded values change. Review the PR, merge it if correct, and watch
ArgoCD reconcile. Then restore:

```bash
make scenario FAULT=none
```

See [scenarios.md](scenarios.md).

## Rollback

### Roll back an application change

Revert the offending commit on `main` and merge the revert. ArgoCD syncs it.

```bash
git revert <sha>
git push origin main   # through a PR, not directly, if protection is on
```

### Roll back an image

Restore the previous digest in `gitops/environments/production/app-values.yaml`
through a PR. Do not retag `latest`.

### Roll back ArgoCD

ArgoCD does not manage itself in this setup. Use Helm:

```bash
helm history argocd -n argocd
helm rollback argocd <revision> -n argocd
```

### Full rebuild

Because Git is the source of truth, the fastest recovery from a destroyed node is
to rebuild the server, reinstall the bootstrap components, and re-apply the root
Application. See [backup-recovery.md](backup-recovery.md).

## Troubleshooting pointers

- Pods stuck in `ImagePullBackOff`: confirm the digest PR was merged and the GHCR
  package is public (or add an image pull secret).
- `CreateContainerConfigError`: the agent secret is missing a required key.
- ArgoCD `OutOfSync` with `selfHeal` on: inspect the diff; something mutated the
  live resource.
- Certificate `False`: check DNS, port 80, and the HTTP-01 challenge.
- Kyverno denies a pod: read the policy message and fix the manifest; do not
  exclude the namespace.

More in [troubleshooting.md](troubleshooting.md).
