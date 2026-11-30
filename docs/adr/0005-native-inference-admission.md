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

## Protected coordination boundary proposal — 2026-11-29

Operator inventory: NTFS volume healthy; current interactive shell is
elevated. Evaluation state and code checkout inherit Authenticated Users
Modify and Users ReadAndExecute from a broadly writable parent. State
contains evaluation database and Docker telemetry file; no matching
evaluation Python processes observed at inventory time. This is not
proof all possible workload launchers are disabled.

Prefer a dedicated admin-provisioned protected root outside that writable
development tree, with independently permissioned runtime code, shared
coordination state, and service-private state/credentials. Use a trusted
machine-accessible Python interpreter, not an unreviewed user-writable
interpreter or checkout for an unattended identity. Do not publish local
account names, SIDs, absolute private paths or ACL dumps.

Keep harness v0.22 unchanged until a separate reviewed coordination-root
migration. Current harness derives PAUSE and execution.lock from the
evaluation resource root; a new independent lock would silently permit
concurrent work. Introduce explicit shared coordination root in a separate
harness change, retaining legacy behavior only when the new service is
disabled. Inventory every producer/consumer including validation worker,
broker, selfcheck and manual pause/recovery procedures. Quiesce all old
clients and verify absence of locks and active inference before synchronized
cutover; deny mixed configurations. Retain existing data and evidence.
Rollback requires stopping new service first, proving no active inference
or unresolved recovery, then restoring the old contract for all clients.

Prototype ACLs only on disposable folders: system/admin ownership and
control; explicit non-elevated participant access to coordination alone;
separate private data and immutable runtime boundary. A shared mkdir/rmdir
protocol is cooperative, not mutual distrust between participants. Validate
permissions under actual non-elevated identities and verify parents cannot
be replaced by unrelated writers. Durable recovery design must be honored
by every participant, not only the new service; no auto-reaping.
Do not change live ACLs, create accounts, grant privileges, install service,
or modify the frozen harness without separate review. Legacy checkout and
data permissions remain an independent hardening item.

## Disposable NTFS ACL prototype — operator evidence

Operator created a disposable ProgramData subtree with protected root
ACL, Administrators/SYSTEM full control, participant read/traverse at
root, read/execute inherited under Runtime, create files/directories
at Coordination with inherit-only Modify on its children, and no
participant grant under PrivateState. All initial directories and
fixtures owned by Administrators. Under the existing account's filtered
medium-integrity token (Administrators deny-only), runtime read
succeeded, runtime write denied, temporary execution.lock mkdir/rmdir
succeeded, private fixture read denied, coordination ACL modification
denied, and attempted nonrecursive coordination-directory deletion
returned an explicit access-denied IOException. Earlier elevated write
was expected and is not restricted-token evidence.

These results establish the basic disposable ACL pattern for one
filtered interactive identity, not a dedicated service account,
cross-identity lock protocol, hostile-participant isolation, or a
production deployment. Verify prototype cleanup separately. Machine
runtime remains a gate: current Python installation is per-user.
No live evaluation state ACL, harness, Ollama, firewall or service
configuration changes performed. Next design work is explicit shared
coordination-root compatibility and migration; do not deploy two
different coordination roots concurrently.

## 2026-11-29 — Development checkpoint and next gates

Phase A operator session cleanup confirmed. Native Phase B accepted 67/67
synthetic tests and integrated read-only observation/synthetic smoke (0.091 s).
The disposable NTFS ACL prototype passed filtered-token enforcement checks;
operator confirmed removal of the exact prototype root. No live ACL changes,
dedicated service identity or persistent native listener.

A separate consumer harness development branch has passed 196 regression
tests for internal shared coordination primitives, agent/worker integration
and orchestration guards. This does not establish live shared-mode launch
or native interoperability. Finish common trusted launch configuration,
mailbox deployment identity, batch propagation and standalone execution
safeguards; then implement native compatibility with the same contract.
Test cross-process exclusion and recovery on disposable roots; actual
restricted identities and protected machine runtime remain mandatory.
Resolve SQLite connection lifecycle issues in the consumer harness.
No unmanaged local client may be assumed to honor cooperative locking.

Owner-approved priorities: complete shared coordination development, audit
accepted infrastructure branch ancestry and deployment drift, then restore
Grafana operational views and validate alert delivery. Independent backup,
off-host restore, capacity and storage permissions remain separate from PVC
persistence. Preserve the existing application deployment boundaries.
Image advisory remediation/review, TLS, private synthetic connectivity and
separately approved real inference remain gates. No main merge, live
migration, inference, new service or operational authorization.
