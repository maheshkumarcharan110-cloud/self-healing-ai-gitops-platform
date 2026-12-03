# Installation

This guide covers local development and a fresh single-node k3s install. Cloud
creation is **not** performed automatically and requires explicit approval.

## Prerequisites

### Local workstation

| Tool | Version used | Purpose |
| --- | --- | --- |
| Python | 3.12+ (3.14.4 used locally) | App and agent |
| make | any recent | Task runner |
| Helm | 3.16.4 | Charts |
| kubeconform | 0.6.7 | Manifest schema validation |
| Kyverno CLI | 1.20.0 | Policy tests |
| Trivy | 0.77.0 | Config and secret scans |
| hadolint | 2.12.0 | Dockerfile lint |
| gitleaks | 8.28.0 | Secret scan |
| Checkov | 3.4.14 | IaC scan |
| actionlint | 1.7.7 | Workflow lint |
| gh | 2.105+ | GitHub auth (needs `workflow` scope) |
| kubectl | 1.31+ | Cluster access (not needed for local tests) |

Tools can be installed in `~/.local/bin`; no root is required for the Go/static
binaries. Python packages are installed into project-local virtualenvs.

### Server

- Ubuntu 24.04/26.04 LTS, x86_64, 4 vCPU, 8 GB RAM, 80 GB disk.
- A non-root sudo user with SSH key access.
- A DNS name you control (for example through Cloudflare).
- Outbound HTTPS for GHCR, GitHub, Let's Encrypt, and OS packages.
- Inbound 22 (restricted to the admin IP), 80, and 443.

## Local development

```bash
git clone https://github.com/<owner>/self-healing-ai-gitops-platform.git
cd self-healing-ai-gitops-platform

make setup-dev
make lint typecheck test
make manifests policy-test
make security
```

If a tool is missing, `make security` skips it with a message. CI installs every
tool and fails if one is missing.

### Run the app

```bash
cd app
.venv/bin/uvicorn src.main:app --reload --port 8000
```

Useful endpoints:

```bash
curl -s localhost:8000/health
curl -s localhost:8000/ready
curl -s localhost:8000/api/info
curl -s localhost:8000/metrics | head
```

### Run the agent CLI

```bash
cd ai-agent
.venv/bin/python -m src.main simulate --incident crash_loop
.venv/bin/python -m src.main diagnose --incident oom_killed --dry-run
```

The CLI uses safe defaults. It does not touch a cluster unless configured to.

## Server hardening

Do this before installing anything.

```bash
# As root, create the operator user.
adduser --disabled-password --gecos "" deploy
usermod -aG sudo deploy
install -d -m 700 -o deploy -g deploy /home/deploy/.ssh
# Paste your public key:
#   /home/deploy/.ssh/authorized_keys
chmod 600 /home/deploy/.ssh/authorized_keys

# Disable password and root SSH login after confirming key access.
sed -i 's/^#\?PermitRootLogin.*/PermitRootLogin no/' /etc/ssh/sshd_config
sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication no/' /etc/ssh/sshd_config
systemctl reload ssh
```

Firewall (Hetzner Cloud Firewall is preferred; `ufw` also works):

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow from <ADMIN_IP> to any port 22 proto tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

Do **not** open 6443 publicly. Use an SSH tunnel for kubectl and ArgoCD.

## Install k3s

```bash
cd self-healing-ai-gitops-platform
PUBLIC_IP=<server-public-ip> ./scripts/setup/bootstrap-k3s.sh
```

The script installs the pinned k3s version, waits for the node, writes a private
kubeconfig for the invoking user, and keeps the API bound to localhost.

Verify:

```bash
kubectl get nodes -o wide
kubectl get pods -A
```

If you are remote, tunnel the API or run kubectl on the server:

```bash
ssh -L 6443:127.0.0.1:6443 deploy@<server>
```

## Install cert-manager and issuers

```bash
export DOMAIN_ADMIN_EMAIL="you@example.com"
./scripts/setup/install-cert-manager.sh
kubectl get clusterissuers
```

The issuer manifests live in `kubernetes/networking/cluster-issuer.yaml`. The
script substitutes the placeholder email; the file in Git never contains a real
address.

Do not enable the app ingress until DNS points at the server.

## Install Kyverno

```bash
./scripts/setup/install-kyverno.sh
kubectl get validatingpolicies.policies.kyverno.io
```

Kyverno must exist before the `security-policies` ArgoCD Application, because the
Application installs `ValidatingPolicy` resources.

## Install ArgoCD

```bash
./scripts/setup/install-argocd.sh
```

ArgoCD is ClusterIP-only. Open the UI through a tunnel:

```bash
kubectl -n argocd port-forward svc/argocd-server 8080:443
```

Get the initial password, change it, and delete the bootstrap secret:

```bash
kubectl -n argocd get secret argocd-initial-admin-secret \
  -o jsonpath='{.data.password}' | base64 -d
# change it in the UI, then:
kubectl -n argocd delete secret argocd-initial-admin-secret
```

## DNS and the public hostname

1. Create an `A` (and optional `AAAA`) record for the app host, for example
   `app.example.com`, pointing at the server.
2. Keep Cloudflare proxying **off** for the first certificate issuance. HTTP-01
   must reach Traefik directly.
3. After the certificate is issued and HTTPS works, you may enable proxying with
   `Full (strict)` TLS.

Never put the domain in Git before it is confirmed. The repository uses
`app.example.invalid` and `DOMAIN_NAME_PLACEHOLDER` intentionally.

## Create the agent secret

The agent needs a GitHub token and a webhook token. Create them out of band:

```bash
export AGENT_GITHUB_TOKEN="github_pat_..."
export AGENT_ALERT_WEBHOOK_TOKEN="$(openssl rand -hex 32)"
# Optional:
export AGENT_LLM_API_KEY="..."
./scripts/setup/create-agent-secret.sh
```

The GitHub token must be fine-grained, scoped to this repository only, with:

- Contents: read and write (to create branches/commits).
- Pull requests: read and write (to open PRs).
- Metadata: read.

It must **not** have workflow, packages, or admin permissions.

## Bootstrap GitOps

```bash
./scripts/deploy/bootstrap-gitops.sh
kubectl -n argocd get applications -w
```

Wait for every Application to become `Synced` and `Healthy`. The first sync pulls
images from GHCR; if the images have not been published yet, the app pods will be
in `ImagePullBackOff`. Publish first (see [deployment.md](deployment.md)).

## Validation

```bash
APP_URL=https://app.example.com ./scripts/validation/validate-platform.sh
```

The script checks nodes, namespaces, workloads, ArgoCD health, Kyverno policies,
issuers, the in-pod health endpoint, and optionally the public HTTPS endpoint. It
is read-only and exits non-zero on failure.

## Next steps

- [Deployment](deployment.md) - publish images, pin digests, enable ingress.
- [Security](security.md) - threat model and controls.
- [Operations runbook](operations-runbook.md) - day-two operations.
