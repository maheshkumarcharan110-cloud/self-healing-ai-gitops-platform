# Cost estimation

All figures are **estimates** and must be confirmed at purchase time. No cloud
resources have been created. Currency is EUR unless noted.

## Target configuration

| Item | Specification | Estimated cost |
| --- | --- | --- |
| Hetzner Cloud server | 4 vCPU, 8 GB RAM, 80 GB SSD (CX32-class) | ~EUR 7/month |
| Primary IPv4 | Required for DNS and inbound HTTPS | ~EUR 0.50/month |
| Automatic backups | 20% of server price (optional but recommended) | ~EUR 1.40/month |
| Domain | `.com`/`.dev`, annual, registrar-dependent | ~EUR 10-20/year |
| Cloudflare DNS | Free plan | EUR 0 |
| Let's Encrypt | Free | EUR 0 |
| GHCR public images | Free for public packages | EUR 0 |
| GitHub Actions | Free minutes for public repositories | EUR 0 |
| Uptime/synthetic monitoring | Optional external service | EUR 0-10/month |

**Estimated total:** roughly **EUR 9-12/month** plus the annual domain, assuming
backups are enabled and no paid observability service is added.

## What drives cost

- **Server size.** 4 vCPU / 8 GB is the minimum comfortable size for k3s plus the
  monitoring stack. A 2 vCPU / 4 GB server will OOM or be unstable with
  kube-prometheus-stack, ArgoCD, and Kyverno.
- **IPv4.** Hetzner charges for a primary IPv4; IPv6-only is cheaper but not
  practical for general users.
- **Backups.** Strongly recommended. Losing the node without a snapshot means a
  rebuild from Git plus secret recreation.
- **Storage.** 80 GB is enough with 7-day Prometheus retention and a 1 GiB agent
  PVC. Increase only if you extend retention.
- **Egress.** Normal demo traffic is negligible. Large log/metric exports could
  incur fees.

## Free-tier assumptions

- The GitHub repository is public, so GHCR storage/transfer and standard Actions
  minutes are free.
- Let's Encrypt certificates are free.
- Cloudflare's free DNS plan is sufficient. Do not enable paid WAF features unless
  there is a requirement.

## Scaling options

| Need | Change | Approx. delta |
| --- | --- | --- |
| More headroom | 8 vCPU / 16 GB server | +EUR 8-12/month |
| Durable metrics | Attach a 20-50 GB volume | +EUR 1-5/month |
| HA control plane | 3 small servers or managed Kubernetes | +EUR 20+/month |
| Managed Postgres/Redis | Add managed services | +EUR 15+/month |
| Paid LLM | Token-based API usage | Usage-dependent; cap it |

The architecture intentionally avoids managed services to keep the demo cheap.
For real production, budget for HA, backups, and a second environment.

## Cost controls

- Set a Hetzner project budget alert.
- Do not create a server until the domain and approval are ready.
- Use `retentionSize` and disk alerts to avoid surprise storage growth.
- Keep images public to avoid GHCR storage charges.
- Cap LLM usage in code and at the provider.
- Delete the server and volumes after the demo if it is not needed.

## What is not included

- Your time and on-call.
- A paid domain privacy service.
- Commercial support for k3s, ArgoCD, Kyverno, or the charts.
- A second environment (staging).
- External log/metric retention.
- Incident response tooling beyond the built-in agent.
