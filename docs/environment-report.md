# Environment report

Date: 2026-12-03. This records the machine and tools used for local development
and validation. It is not a claim about the production server.

## Host

| Item | Value |
| --- | --- |
| OS | Ubuntu 26.04.1 LTS |
| Architecture | x86_64 |
| CPU | 4 vCPU |
| RAM | 7.1 GiB usable |
| Free disk | ~159 GB at inspection time |
| Python | 3.14.4 |
| Git | 2.53 |
| GitHub CLI | 2.105 |
| Docker | **not installed** |
| kubectl | **not installed** |
| k3s | **not installed** |
| Passwordless sudo | **not available** |

## GitHub identity

`gh auth status` reports an authenticated account
(`maheshkumarcharan110-cloud`) with scopes:

- `gist`
- `read:org`
- `repo`

The `workflow` scope is **missing**. GitHub rejects pushes that add or modify
`.github/workflows/*` without it. Refresh with:

```bash
gh auth refresh -s workflow
```

The parent home directory (`/home/mahesh`) is a separate Git repository. Its
`.git/config` was found to contain a plaintext credential. The value was not
printed, logged, or committed. The credential should be rotated by the user, and
that file must never be committed. This project uses a nested repository inside
`Documents/projects/self-healing-ai-gitops-platform`.

## Tools installed in `~/.local/bin`

| Tool | Version | How |
| --- | --- | --- |
| Helm | 3.16.4 | Release tarball |
| Trivy | 0.77.0 | Release tarball |
| kubeconform | 0.6.7 | Release tarball |
| Kyverno CLI | 1.20.0 | Release tarball |
| gitleaks | 8.28.0 | Release tarball |
| hadolint | 2.12.0 | Release binary |
| actionlint | 1.7.7 | Release tarball |

Checkov 3.4.14 was installed in a temporary virtualenv at
`/tmp/opencode/cv` for validation. It is not on the default `PATH`; `make security`
skips it when absent. CI installs it explicitly.

## Python virtualenvs

- `app/.venv` (Python 3.14.4)
- `ai-agent/.venv` (Python 3.14.4)

The Docker images use Python 3.12 slim for compatibility. CI tests with Python
3.12. Local tests ran on 3.14.4. This version skew is intentional but should be
watched; if a dependency behaves differently on 3.12, CI will catch it.

## Validation results

| Command | Result |
| --- | --- |
| App pytest | 18 passed, 89% coverage |
| App ruff | clean |
| App strict mypy | clean |
| Agent pytest | 85 passed, 76% coverage |
| Agent ruff | clean |
| Agent strict mypy | clean |
| Helm lint (both) | pass |
| Helm template | 16 resources (app 7, agent 9) |
| kubeconform rendered | 14 valid, 2 skipped (ServiceMonitor schema) |
| kubeconform policies/monitoring | 7 valid, 11 skipped (CRD schemas) |
| Kyverno tests | 14/14 passed |
| Trivy config | 0 HIGH/CRITICAL |
| Trivy secret | 0 findings |
| hadolint | clean |
| Checkov | 0 failed |
| gitleaks | 0 leaks |
| actionlint | run after git init; see PROJECT_PROGRESS |

## Constraints encountered

1. **No Docker.** Images cannot be built or run locally. The Dockerfiles and CI
   build job are ready.
2. **No passwordless sudo.** System packages (Docker, k3s, kubectl) cannot be
   installed non-interactively.
3. **No cluster.** Manifests are rendered and schema-validated, but never applied.
   ArgoCD, Kyverno admission, cert-manager, and the agent's live collectors are
   unexercised.
4. **No domain or cloud credentials.** Ingress and DNS remain disabled/placeholder.
5. **No `workflow` scope.** Workflow files can be committed locally but not pushed
   until the scope is refreshed.

## Network

Outbound HTTPS worked for GitHub release downloads and Helm repositories. No
inbound ports were opened on this machine. No cloud resources were created.

## Reproducing the environment

See [installation.md](installation.md) for the full tool list and commands. The
versions above are the ones actually used for the recorded results.
