# ADR 0005 — Native inference admission boundary

Date: 2026-11-29. Status: proposed Phase B design; no implementation or
listener authorized. Phase A technical acceptance: 2095323.

## Reuse existing coordination

Reviewed private evaluation harness revision 81e975a (agent.py,
validation_mailbox.py, validation_worker.py). Existing atomic mkdir
execution.lock excludes normal benchmark and validation work; stale lock
requires operator review. PAUSE is an operator stop for new work, not an
active cancellation contract. Preserve v0.22 and do not import its broker,
GitHub access, evidence database or job execution into a network service.
Use the exact same resolved local resource root after operator verification.
Only remove a lock acquired by this process after confirmed safe completion;
never auto-reap by age or PID. Unexpected interruption or unknown upstream
state retains lock and inhibits new admission. Do not modify existing lock.
Inspect Windows ACLs and reparse-point handling; sharing a writable root
may expose evaluation evidence. Do not grant a new identity broad access
to that root merely to acquire a lock. Until a safe identity/ACL boundary
is proven, use a supervised local test only.

## Proposed topology

Authorized client -> Kong private proxy -> authenticated native Windows
admission service -> existing loopback Ollama. Evaluation runner and
validation executor continue their existing supervised path and coordinate
with the service via the shared execution lock. Direct local Ollama clients
remain a bypass: this is cooperative exclusion among participating clients,
not OS-enforced exclusivity against arbitrary local processes. Inventory
and prohibit competing unmanaged inference during acceptance. No raw
Ollama network listener, no management endpoints, no cross-host failover.

Stage B0: read-only host inventory, verify resource root, locks, PAUSE,
Ollama listener, installed digests and resident state; no model load.
Stage B1: standalone policy/core, fake runtime, deterministic tests and
local-only synthetic endpoint if approved. No Ollama calls during fake
tests. Stage B2: review Kong advisories and image remediation, then
separately approve restricted authenticated TLS connectivity to a native
synthetic endpoint. Confirm real cluster-to-host route and source identity
before choosing bind address/firewall rules; do not assume host.docker.internal
is routable or exclusive. Reject bypass, unauthenticated and unexpected
sources; no TLS verification bypass. Stage C: separately approved one
real model/consumer, cold start, cancellation, unload, measured resource
impact. No Windows listener/firewall changes in B0/B1.

## Initial policy candidate

One active request, no waiting queue, no retries. Strict versioned JSON
schema and byte limits, reject duplicate/unknown fields, no user-selected
URL, arbitrary options, shell, paths or tools. Initial synthetic contract
is deliberately not an Ollama-compatible API. Proposed first real model
gemma4:12b (prior extraction benchmark candidate); verify exact installed
digest and configuration before approval. Initial ceiling context 4096,
output 512 tokens, no thinking, nonstreaming, keep_alive=0. Select final
model and limits after bounded tests. Never silently truncate input;
validate actual context budget or reject conservatively before real use.
Bound request and response bytes; implement actual end-to-end deadline
rather than assuming socket inactivity timeout guarantees cancellation.

Existing non-GPT-OSS preflight thresholds: GPU utilization <=25%, temperature
<75 C, free VRAM >=11000 MiB, available RAM and available commit >=12288 MiB,
no resident model, installed allowed digest. GPT-OSS existing thresholds
14000/24576 MiB do not imply Phase C approval. Validate finite, fresh
telemetry and expected device identity. Acquire shared lock atomically,
then check PAUSE, runtime health, resources and model identity; recheck
PAUSE immediately before dispatch. Unknown telemetry or runtime failure
denies admission. Admission thresholds are pre-start only; active GPU
utilization is expected. Active thermal/resource stop policy requires
separate evidence and cancellation tests. PAUSE blocks new work, cannot
guarantee immediate interruption. On timeout/disconnect/uncertain completion
hold lock and deny further work until termination and unload established;
no blind retry, no arbitrary process kill, no assumption an empty resident
list alone proves no in-flight work. Explicit operator recovery runbook.
Never delete existing PAUSE or execution.lock automatically.

## Security and telemetry

Fixed endpoint and caller credentials separate from Kong consumer key,
constant-time secret verification, no credential in repo/arguments/logs.
Bound HTTP connections, request duration, content type and body; reject
unsupported methods and paths. No prompt/response or arbitrary exception
logging. No GitHub token, Docker socket, Kubernetes credentials, admin
privileges or evaluation DB access required. Prefer distinct least-privilege
identity after validating ACL and coordination contract. Expose only bounded
aggregate admission outcomes (fixed reason labels), active requests,
latencies, model loading/runtime and GPU gauges with freshness. No fake
measurements, prompt labels, high-cardinality request IDs or secrets.
Reuse central Prometheus after authenticated/scoped transport is validated.

## Acceptance

Fake runtime tests: PAUSE, existing lock, simultaneous acquisition, invalid
requests, stale/unavailable telemetry, threshold edges, unknown model,
unexpected resident, runtime failure/timeout, unsafe cleanup and lock
retention; release only owned lock on known-safe completion. Verify no
state-changing operations in read-only inventory. Real connectivity and
inference require separate explicit approval and evidence. Review exact
Kong pinned image vulnerabilities before real consumer connection.
No main merge, service deployment, model download or changes to harness
authorized by this ADR.
