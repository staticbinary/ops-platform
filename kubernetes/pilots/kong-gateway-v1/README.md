# Kong Gateway v1 — isolated synthetic pilot

Current status: deployed isolated synthetic pilot; technical acceptance tests
passed. Historical checkpoints below describe earlier stages. Do not apply
the unrendered credential fixture as a live configuration. Its key is deliberately
a non-secret placeholder; generate an independent random credential locally
and put rendered config in a protected Secret for eventual deployment.
Keep credentials out of Git and terminal transcripts. Use pinned image
digests, explicit UID/GID, no service-account token, drop capabilities,
non-root security contexts, resource requests/limits and separate namespace.
One worker, one gateway replica, internal-only services, no Traefik ingress,
no admin listener, no AI plugins or GPU access. Metrics/status listener separate.
NetworkPolicy enforcement must be checked rather than assumed on Docker Desktop.

First validate with exact Kong image and KONG_DATABASE=off, KONG_PLUGINS=
key-auth,rate-limiting,request-size-limiting,prometheus using kong config parse.
Run with no network and bounded resources, read-only fixture mount. Validate
synthetic upstream source and pin a minimal Python image before deployment.
Then validate live startup, authorized GET/POST, missing/wrong key, hidden
credentials, route/method rejection, oversized payload, 429, metrics, no
admin port, resource footprint and cleanup. Rate limit is local per replica,
not a GPU concurrency or token budget. No real inference or public access.
See ADR 0004 for evidence and remaining security gates.

## Revised synthetic upstream candidate

Python Alpine image rejected after Scout reported 1 critical and 12 high
findings. Its source is retained as historical candidate only. Operator
confirmed nginx executable in the pinned Kong image at
/usr/local/openresty/nginx/sbin/nginx (also /usr/local/bin/nginx).
Use standalone nginx.conf, one worker, UID/GID 1001, no credentials or
request logs, writable temporary directory only, no Kong entrypoint.
Proposed upstream limit 64Mi/100m; validate startup and footprint.
Validate nginx -t with no network, read-only root filesystem and bounded
/tmp tmpfs before preparing Kubernetes resources. Runtime tests must prove
GET/POST, exact paths, rejection of forwarded nonempty apikey and actual
Kong policy enforcement. No upstream image deletion or live deployment.

## Kubernetes candidate (2026-11-29)

Operator's standalone NGINX -t succeeded with restricted container settings;
early default /tmp/logs/error.log warning occurred before config was loaded.
Pass -e stderr explicitly on startup and repeat restricted runtime check.
The old Python fixture is not used. Namespace is separately managed; render
with kubectl kustomize, then validate server-side after namespace exists.
The manifests require an independently generated immutable Secret named
kong-pilot-config containing kong.yml (replace exactly one placeholder in
reviewed template with cryptographically random local key). Never create the
Secret from unmodified template or commit rendered YAML. Create via stdin
without printing its content; no kubectl apply last-applied annotation on
Secret. Keep test key in operator memory, no command-line credential values.
No public services, Ingress or admin listener. Local port-forward is for
functional testing only and does not validate NetworkPolicy enforcement.
Metrics stay local until a separate reviewed Prometheus scrape change.
Verify DNS labels and policy support before applying. Restricted PSA labels,
non-root UID/GID 1001, read-only roots, no token, all caps dropped, bounded
emptyDirs and resource limits; runtime behavior still unverified. Both
workloads use same digest; limits 512Mi/1 CPU and 64Mi/100m respectively.
No modifications to existing namespaces. Recreate strategy intentional for
single-replica pilot. Review rollout before real traffic; delete only pilot
namespace for complete rollback after confirming ownership. No production
consumer, inference, TLS edge or cross-host route in this pilot.

## Functional deployment evidence — 2026-11-29

Server dry run accepted ten resources; immutable rendered Secret created
with random 256-bit local key. Both deployments rolled out first attempt,
1/1 each, zero restarts. Local loopback port-forward status ready. Missing
and wrong key 401; initial valid-key tests in another PowerShell session
had empty key, recovered locally from Secret without printing; GET/POST
200 with exact synthetic JSON, demonstrating no nonempty apikey forwarded.
Unknown suffix and DELETE 404. 20,000-byte POST 413 from Kong; after window
reset five GETs 200, next two 429. Local metrics included 200=7 (service),
401=10, 413=1, 429=2 (Kong), nginx metric errors=0, datastore reachable=1
(DB-less, not evidence of a database). Snapshot gateway 80Mi/2m, upstream
2Mi/1m, node 3812Mi/274m, 12% memory. Not a controlled load test or equivalent
comparison to legacy AI Gateway. From existing Prometheus pod, direct
upstream 8080 and gateway status 8100 timed out before policy change.
This verifies observed denied paths, not every possible isolation path.

Next: add only status port 8100 ingress from app=prometheus pods in
ops-platform. This also permits readiness/status HTTP paths on that port,
not just /metrics (NetworkPolicy is L3/L4). Proxy and upstream must remain
denied. Verify actual pod labels and repeat connectivity tests. Central
scrape job kong-pilot uses optional existing file discovery directory;
local kong-pilot.json target kong-pilot-status.kong-gateway-pilot.svc.cluster.local:8100.
Preserve all existing external target keys; patch only new key, not replace
ConfigMap. Main config subPath requires controlled Prometheus rollout;
validate exact candidate config and existing rules first, snapshot live
config/deployment, compare drift and retain PVC. Verify existing worker,
blackbox and historical data after rollout. No deployment of monitoring
change yet. No new alerts/dashboard, real inference, public route or
security remediation acceptance. Port-forward is not a network isolation
test. Explicit stop/cleanup, broader policy testing and no-admin listener
verification still open.

## Central monitoring acceptance — 2026-11-29

Scoped status ingress server dry run: existing four policies unchanged,
one new policy accepted. Prometheus app label verified. After apply,
Prometheus retrieved all four Kong counters via service DNS on TCP 8100;
direct upstream 8080 and proxy 8000 remained denied (timeouts).
This is an observed source-specific test, not exhaustive network isolation.

Pre-rollout configuration and external targets and deployment JSON saved
locally. Candidate drift check passed (only Kong scrape job added);
initial standalone promtool check lacked Kubernetes service-account files,
so validation moved inside existing Prometheus pod with a temporary config.
Candidate syntax and all 14 rules passed; missing Kong discovery file was
expected before target registration. Patched only kong-pilot.json, preserved
both existing discovery keys. Applied config and controlled restart
succeeded. No PVC replacement or gateway restart.

Central query kong_http_requests_total returned the same four counters:
200=7, 401=10, 413=1, 429=2. Historical up query at epoch 1795928400
matched all 11 prior series exactly after restart. Current up query
returned 14/14 targets up (13 previously); existing external worker and
blackbox scrape targets retained. Worker telemetry age 69.803 seconds.
PVC remained Bound, same original 20Gi volume. StaticOps 13/13 pods Ready,
Kong 2/2 Ready with zero restarts; new Prometheus pod zero restarts.
These are point-in-time checks; blackbox scrape up does not independently
prove probe_success, nor does the historical query prove every sample
was retained. No real inference or production consumer enabled.

Remaining synthetic closeout: verify exact route negative cases, no admin
listener, authorized in-cluster client and forbidden paths, confirm actual
STATICbrief probe_success, remove temporary test access and credential
copies. Image vulnerability review remains a gate before real consumers.
No dashboard or alert delivery acceptance claimed.

## Phase A technical acceptance — 2026-11-29

Exact negative paths /pilotx, /x/pilot, /pilot/extra all 404. TCP listener
inspection in Kong pod showed only 8000 and 8100, no Admin API listener.
Temporary client used existing Prometheus image pinned by digest, nonroot,
read-only root, no service account token or API key, bounded resources and
600-second deadline. Server dry runs and startup passed. With temporary
egress permission for proxy and DNS, client got 401 from proxy (reachable
but unauthenticated), and timed out connecting to upstream and status.
Both temporary client pod and egress policy explicitly deleted.
All six blackbox probe_success values were 1, including remote STATICbrief.
Final snapshot after approximately 30 minutes: two pods Ready, zero
restarts, three ClusterIP services without external IPs, five permanent
NetworkPolicies. Kong 88Mi/1m, upstream 2Mi/1m. Point-in-time idle footprint,
not throughput benchmark. No real model or application traffic.

Technical tests passed; operator confirmation of stopped loopback
port-forward and removal of local credential variables remains outstanding.
Do not treat passing synthetic tests as security clearance for real traffic.
Before Phase B/C connectivity, review exact Kong image advisories,
applicability and available remediations; re-scan and explicitly approve
remaining risk. Plan global admission across evaluation and application
clients, preserve Ollama loopback, no raw management endpoints, no
unapproved listener/firewall changes. Grafana dashboard, alert delivery,
load, restart resilience and rollback drill not accepted by these tests.
Feature branch only; no main merge.
