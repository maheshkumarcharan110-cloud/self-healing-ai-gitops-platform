# Production environment
#
# This directory is the only location the AI agent is allowed to modify
# (together with helm/). Every change goes through a pull request and CI.
#
# Before first deployment:
#   1. Replace the image tag/digest via the publish workflow (automatic).
#   2. Replace `app.example.invalid` with the confirmed domain.
#   3. Set `ingress.enabled: true` after DNS and cert-manager are ready.
#   4. Create the AI agent secret and the Grafana/Alertmanager secrets.
