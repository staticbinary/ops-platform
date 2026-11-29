# ADR 0004 — Private Kong Gateway v1 pilot

Date: 2026-11-29. Status: Phase A synthetic pilot deployed; technical tests passed.
Operator session cleanup confirmation and real-consumer security gate remain open.

## Evidence and edition

- Kong OSS 3.9.5 released November 19; official Docker tag kong:3.9.5 listed:
  https://github.com/kong/kong/releases
  https://hub.docker.com/_/kong
  https://github.com/Kong/kong/blob/master/LICENSE
- Enterprise free mode removed in 3.10.0.0 (2025-03-27):
  https://developer.konghq.com/gateway/changelog/
- Standard plugin candidates: key-auth, rate-limiting (local policy),
  request-size-limiting, prometheus. Verify exact image schemas and
  compatibility rather than assuming current commercial docs apply to 3.9.5.
  https://developer.konghq.com/plugins/
- DB-less configuration is supported:
  https://developer.konghq.com/gateway/db-less-mode/
- AI Proxy documentation describes a broad range of versions and providers;
  native Ollama support/streaming/usage behavior in exact OSS image not yet
  established. Standard proxy of a narrowly bounded inference API is baseline.
  https://developer.konghq.com/plugins/ai-proxy/
  Advanced AI rate limiting requires AI license:
  https://developer.konghq.com/plugins/ai-rate-limiting-advanced/

Check actual image digest, bundled plugin schemas, vulnerabilities and
maintenance status before activation. No paid subscription or trial dependency.

## Proposed architecture

Single replica, DB-less declarative configuration in separate namespace,
ClusterIP only initially, no public ingress, no Kong Ingress Controller
or replacement of existing Traefik. Keep administration disabled or
loopback-only; separate internal status/metrics endpoint. Credentials
in local Kubernetes Secrets, not tracked config; no token or prompt logging.
Use exact approved image digest after inspection. Evaluate official Helm
chart compatibility with pinned OSS version; minimal manifests acceptable
if chart introduces unnecessary dependencies. No new database.

Phase A: isolated CPU-only gateway pilot against deterministic internal
test upstream. Validate exact route/method boundaries, key authentication,
credential hiding, unauthorized rejection, request size/rate rejection,
zero upstream retries for inference, metrics and independent lifecycle.
No real inference route, no model load, no GPU work.

Phase B: validate private cluster-to-native-host reachability without
changing existing Ollama loopback binding. Prefer a dedicated bounded
host-side admission service rather than exposing raw Ollama. Explicitly
approve listener/network/firewall changes. TLS/authentication and
source restrictions at boundary; no bypass or public path.

Phase C: one local inference consumer, allowlisted model/operations,
bounded body/context/output/time, global concurrency and gaming pause,
cancellation/unload behavior and offline response. Gateway rate limits
are not token budgets or GPU admission. Shared policy must cover
competing clients and evaluation jobs; do not assume current supervised
runner provides global enforcement. Do not expose pull/delete/create
or other management endpoints. No automatic cross-host failover/retries.
Measure gateway vs model latency and GPU/runtime observations separately.
No prompt/response capture. Keep existing monitoring and app independent.

Phase D: onboard private application consumers individually with
scoped credentials and limits; no mandatory dependence for deterministic
application functions. Additional models, secondary GPU worker, MCP
and broader products are later demand-driven decisions.

## Acceptance and non-goals

Exact image/config validation, isolated route/auth/limit regressions,
no admin or upstream bypass, real metrics, explicit resource admission
and fail-closed behavior before inference activation. Preserve private
hostnames and credentials outside public Git. No deployment, purchase,
model download, harness expansion or merge authorized by this ADR.

## Preflight findings — 2026-11-29

Remote WSL administration restored using the original ED25519 identity and
strict verification of the previously trusted host key over Tailscale.
Verified remote Docker Desktop Kubernetes context, Git 2.53.0, Docker
29.9.3, Helm 4.2.3. No new key or remote API exposure. Private SSH details
remain local.

Legacy interview demo: operator 2.4.0 and AI Gateway 2.3.0-distroless.
DataPlane Ready=False (Konnect gateway unprogrammed, API auth invalid);
no resource requests/limits. Gateway consumed 6101 MiB, operator 142 MiB.
Owner confirmed trial deactivation removed cloud configuration. Local
configuration reference backup (11 resource definitions plus Helm metadata,
two SHA-256 hashes recorded locally) is not a complete restorable release.
Additional Konnect resource backup was requested but not confirmed.
Removed data plane normally; its certificate and obsolete Konnect gateway
required targeted test-and-remove JSON patches for the single remote cleanup
finalizer. Remote cleanup bypassed, cloud absence based on owner report.
Auth config finalizer cleared normally. Helm uninstall and namespace
deletion succeeded; no remaining matching cluster RBAC/webhooks.
CRDs deliberately retained. StaticOps 13/13 Ready, Traefik 1/1, Prometheus
zero restarts. Node memory snapshots 10017 -> 4592 -> 3804 MiB, 32% -> 12%;
not controlled measurements of individual resource release.

Exact Kong image: docker.io/library/kong@sha256:80ab879a8a76be649f753378bea7afeeb6176150151a003d8d112d42aaf37e8c.
Linux/amd64, image inspect 528501245 bytes, runtime 3.9.5, UID/GID 1001,
non-root. No-network 512 MiB/1 CPU version check passed. Core four plugin
directories present; also ai-proxy, ai-prompt-guard, ai-prompt-template,
ai-prompt-decorator, ai-request-transformer, ai-response-transformer,
opentelemetry. Presence is not licensing/behavior acceptance.

Docker Scout 1.28.0: 224 packages indexed; 56 findings in 15 packages,
0 critical/high, 52 medium, 4 low per scanner classification. Some medium
findings have CVSS >=7.5. Available fixes reported for krb5, expat and
glibc; other findings lack fixes. Upstream 3.9.5 changelog reports nginx
security patches CVE-2026-123007 and CVE-2026-123633:
https://github.com/Kong/kong/blob/master/CHANGELOG.md
Separate Kong advisory review:
https://developer.konghq.com/support/security/
Scanner output is a snapshot, not a security certification. Restrict to
isolated synthetic pilot; review applicability/remediation and re-scan
before real consumer onboarding. No public ingress or inference.

Next gate: exact-image declarative parse with four-plugin allowlist and
non-secret fixture key. Pin and inspect deterministic Python upstream image
before generating live deployment manifests. No cluster mutation authorized
by this commit.

## Fixture validation checkpoint

Initial exact-image declarative parse rejected regex path prefix ~^/; Kong
requires ~/. Corrected to ~/pilot$; repeat parse and verify exact route
behavior including prefixed/suffixed paths at runtime. No live gateway.
Python upstream linux/amd64 image pinned to
python@sha256:d76f585fb0d5107dd47143da5e61554fd9cae656a30f3470f815cb8475769b6a.
Pull successful; AST syntax passed in network-disabled container as UID/GID
10001, memory 128 MiB, 0.5 CPU. Functional and vulnerability checks pending.

## Synthetic upstream security gate — 2026-11-29

Corrected exact-image Kong declarative parse passed on clean checkout
b6eba80. Pinned Python Alpine image syntax passed but Scout 1.28.0
reported 57 packages, 17 findings in seven packages: 1 critical,
12 high, 3 medium, 1 low. Critical zlib CVE-2026-4738 has reported
fix 1.4-r0; OpenSSL and musl fixes also reported. SQLite high finding
has no reported fix. Scanner findings are not established exploitability
in the fixture. Reject this candidate for deployment; no live upstream.

Prefer evaluating the already pinned Kong image's bundled OpenResty/NGINX
as a separate deterministic HTTP fixture, with its own minimal config
and non-root, bounded process. This avoids a second image dependency;
does not remediate Kong's existing findings. Inspect executable first,
then validate configuration and behavior. Python source remains historical
candidate until replacement validated. No image deletion, runtime
deployment, public exposure or inference authorized.

## Phase A decision checkpoint

Proceed only with design of Phase B admission boundary. See
kubernetes/pilots/kong-gateway-v1/README.md for complete observed acceptance
and outstanding gates. No real inference activation authorized.
