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

## Deployment evidence — 2026-11-29

Operator validated candidate config and 14 alert rules with promtool and
server-side dry-run. Applied optional local target ConfigMap and reviewed
Prometheus deployment/config; rollout succeeded. Initial PowerShell literal
JSON lost quotes; corrected via UTF-8 JSON file and ConfigMap from-file.
Observed asynchronous volume projection and eventual target discovery without
restart. Operator reported probe success; exact final numeric probe result
was not pasted. Prior independent HTTPS Blackbox probe returned success=1,
HTTP 200, 117.495ms. Worker target added by file alongside application target,
without another rollout. After eight discovery polls Prometheus returned all
18 worker metrics, guest/GitHub/backup observed=1 and GitHub/backup healthy=1.
Worker collection timestamp advanced across observed snapshots. Accepted
worker ingestion; exact post-change application probe value, Grafana UI,
notification delivery and post-cross-host historical query regression not
independently captured. Main remains unchanged. Private target values stay
outside Git. No public routing changes.
