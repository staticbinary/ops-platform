# Cross-host observability v1

Optional local ConfigMap `staticops-external-targets` in ops-platform mounts
as a directory (not subPath) at /etc/prometheus/external. Do not commit actual
private target addresses. Use file discovery JSON arrays, e.g.
`[{"targets":["https://app.example.invalid/api/health"],"labels":{"service":"example"}}]`
as blackbox-app.json and
`[{"targets":["app.example.invalid:443"],"labels":{"service":"example"}}]`
as worker-app.json. Omit worker file until endpoint is approved and healthy.
The blackbox job reuses the existing Service Reliability dashboard; external
worker metrics can be queried directly in Grafana Explore. No new dashboard
provisioning required for v1. The worker endpoint must use trusted HTTPS.
Do not enable insecure TLS. No new public listener.

Validate candidate Prometheus config AND candidate rules with promtool of
the deployed version before applying. Use a local ConfigMap with only
reviewed target files; check existing ConfigMap before changing it. Apply
only Prometheus ConfigMap and deployment from this branch after explicit
operator approval, keeping the accepted persistent claim. One initial
Recreate rollout is required because the old config uses subPath; later
file discovery changes do not require a rollout. Verify current historical
and fresh query baselines after rollout. Check probe_success, scrape up,
HTTP status, latency, TLS expiry, worker timestamp and observation flags.
up=1 means a scrape succeeded, not that the probed service or backup works.
Absent targets before configuration are expected; this is not an inventory
reconciliation mechanism. Alert rules do not prove notification delivery.
No automatic remediation. Never delete the existing claim to roll back.
