# Kong Gateway v1 — isolated synthetic pilot

This directory is a pre-deployment candidate. No live Kubernetes manifests
yet. Do not apply the fixture as a live configuration. Its key is deliberately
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
