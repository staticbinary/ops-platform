# ADR 0004 — Private Kong Gateway v1 pilot

Date: 2026-11-29. Status: proposed evaluation, not deployed.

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
