# Native inference admission — Phase B.1 synthetic core

This directory contains a standalone policy and cooperative execution-lock
core, plus a fake runtime used exclusively in tests. No CLI/server, network
listener, GPU probe, Ollama adapter, model execution, or production state
root is configured. Tests use fresh temporary directories, never the live
evaluation root. Python standard library only.

Run from repository root:

    python -m unittest discover -s tools/inference_admission -p "test_*.py" -v

The request contract is deliberately synthetic (version 1, operation
synthetic, exact model name); no prompts or options accepted. The proposed
model digest is passed by trusted local configuration; tests use a fake
digest. No model download. Initial thresholds mirror existing non-GPT-OSS
evaluation policy. Fake snapshots use a monotonic time base; a real adapter
must independently establish fresh device telemetry and model identity.
No real deadline/cancellation guarantee is implemented: synthetic runtime
receives a deadline, and late or uncertain completion retains the lock.
The real adapter and HTTP connection budgets remain separate work.

State uses atomic mkdir of execution.lock, the same protocol as the
existing harness. A preexisting lock is never reclaimed. PAUSE inhibits
new work; it is not cancellation. An unverified execution or cleanup
retains the lock where possible and requires operator review. Directory
identity checks are best effort in a cooperative trusted local directory,
not protection from a malicious writer or all filesystem races. No service
identity or ACL changes yet. Live evaluation root must not be used for
these tests. No main merge or real consumer activation.

Phase B.0 inventory (operator observed 2026-11-29): Ollama 0.40.19 loopback
only, three installed model digests, no resident model, all three
coordination markers absent. RTX 5070 Ti 14717 MiB free, 4% utilization,
42 C; available RAM 30435 MiB, available commit 14869 MiB. Python 3.14.6.
Existing evaluation root grants Authenticated Users Modify: hardening and
identity isolation remain a gate before persistent service. Do not alter
ACLs blindly. Phase A port-forward absent and operator confirmed
credential cleanup. StaticLab and STATICbrief are future independent
consumers; this core belongs to StaticOps shared infrastructure.

## Initial regression and recovery hardening

Operator reported 16/16 tests passing on d4b156e under Windows Python
3.14.6; live PAUSE, agent.lock and execution.lock absent and ollama ps
empty afterward. No actual inference or shared-root mutation.
Follow-up adds a process-local recovery latch for uncertain completion,
lock identity or cleanup, including interruption. Recheck snapshot age
and clock before dispatch. Existing shared lock remains authoritative
across cooperating processes. A missing/deleted lock cannot protect
other processes or survive service restart via this local latch; do not
claim persistent recovery or hostile-writer protection. Real service
activation requires protected coordination and explicit recovery procedure.
Six new test methods cover missing/replaced lock, uncertain acquisition,
interrupt, invalid clock and aging snapshot. Run all 22 methods before
acceptance. No host changes authorized by this commit.

## Read-only native observation candidate

Operator reported 22/22 passing in 0.034s on 8cc0ab3. New telemetry.py
is a one-shot Windows observation CLI, not a server or execution adapter.
Reads NVIDIA metrics via explicitly configured absolute executable,
GlobalMemoryStatusEx and GetPerformanceInfo (uses lesser available commit
value), fixed loopback GET /api/tags and /api/ps only. No environment
proxy, redirects, prompts, management calls or state-root access.
The oldest sample timestamp determines freshness. Bounded JSON and
subprocess timeout; HTTP socket timeout is not an absolute deadline.
Observe-only eligible is NOT an admission grant: no lock or PAUSE check,
no dispatch and no guarantee resources remain available. A trusted local
operator supplies approved digest. Real integration remains pending.
13 additional fake-probe tests, 35 total; no live resources in tests.
ACL hardening, process identity, actual deadline and network/service
security gates remain open. No real inference or listener.

## Native observation acceptance and synthetic HTTP contract

Operator verified 35/35 tests in 0.040s at a1286da; real observation was
eligible at 0.079s age: VRAM used 1456/16303 MiB, GPU 2%, 41 C,
RAM 29933.59 MiB, available commit 14541.59 MiB, zero resident models,
exact approved gemma4:12b digest. All live coordination markers absent,
working tree clean and no model loaded. This is observation only.

api_contract.py is a pure transport-neutral request/response contract:
POST /v1/synthetic, separate 256-bit bearer credential supplied locally,
strict headers and framing, exact bounded JSON schema delegated to core.
No actual listener, sockets, credential storage, real inference or service
identity. 13 additional tests (48 total) use fake core or temporary state.
Status mapping: completed 200, malformed 400, unauthenticated 401, unknown
path 404, wrong method 405, missing length 411, size 413, type 415, busy 429,
resource denial/recovery 503. Fixed reason labels only, no payload or key
echo. An eventual transport must reject oversized framing before reading
body, enforce bounded connections and actual deadlines, preserve duplicates,
close connections on error, verify TLS and trusted callers; this pure
contract does not establish those properties or serve as a public HTTP
implementation. Real credential lifecycle, persistent recovery, state ACL,
Kong image review and private connectivity remain open.

## Finite loopback smoke transport

Operator reported all 48 tests passed on 5489d3e. Added a finite, one
connection, ephemeral IPv4 loopback-only smoke transport and 12 actual
socket tests (60 total). No CLI or persistent service. Tests generate
a credential in memory and use isolated temp state and fake runtime.
API preflight rejects invalid authentication/framing/size before reading
the remaining body; header reads may already include bounded body bytes.
Absolute socket read deadline and bounded header/body bytes, close after
one response, no keepalive/pipeline support. A pipelined suffix already
read is rejected; later bytes are not processed. This is intentionally
restricted HTTP/1.1 test code, not a hardened or production HTTP server.
No TLS, real adapter, persistent identity, cancellation or live state access.
Socket time limits do not guarantee core execution deadlines. Before
persistent service select a supported production transport, prove TLS,
connection handling and recovery, and address filesystem ACL and Kong
security gates. No listener remains after each test.

## Windows socket shutdown correction

Operator observed 59/60 passing on ab4b7cc, with WinError 10054 while
receiving the oversized-header rejection. Likely cause: server closes
with unread inbound bytes, allowing TCP reset to obscure the 431 response.
After sending response, half-close write side and discard at most 4096
additional bytes within 0.5 seconds, without parsing or dispatching them.
Header and body acceptance limits unchanged. Extreme/continuing input may
still reset a connection; delivery is best effort. Keep original failing
case unchanged and add tests for rejected large body, byte cap and timeout.
63 total tests, awaiting operator run. No live deployment.

## Loopback acceptance and combined smoke candidate

Operator reported 63/63 tests passed on 3faf342 after Windows shutdown
correction. The one-shot smoke.py combines real read-only observation
with the existing synthetic admission/API/loopback layers; only fresh
temporary state and an ephemeral random key, no configurable shared root.
Four sequential exchanges check unauthorized, PAUSE, busy, then live
resource observation with a deterministic no-I/O synthetic completion.
An ordinary denial is distinct from failure and is not permission to
override thresholds. Four extra tests (67 total) use fake observations.
No real inference, persistent listener, Windows permission or firewall
changes. This local test transport is not the production transport.
Probe socket timeout is not a guaranteed wall-clock deadline; no
adversarial loopback or persistent recovery guarantee. Next gate is
protected coordination state and least-privilege service identity,
then supported TLS transport and Kong image/security review.

## Integrated local acceptance — 2026-11-29

Operator verified 67/67 tests in 0.462s on ca37ae1; live-observation
synthetic smoke passed in 0.091s: unauthorized 401, paused 503, busy
429, synthetic completion 200; one observation and one synthetic call,
temporary busy lock preserved, owned temporary lock removed. Live
PAUSE, agent.lock and execution.lock absent, no resident models, clean
working tree. These are disposable-state tests, not live shared-lock,
persistent service, actual inference or Kong connectivity acceptance.
Phase A operator confirmed local credential cleanup and no port-forward
listeners during B.0 inventory.

## Persistent coordination design gate

The existing evaluation root has Authenticated Users Modify; do not
grant a new service principal unrestricted access to evaluation state
or assume directory identity checks defeat local writers. First inventory
actual harness and worker identities, ACL inheritance, reparse points,
and volume filesystem; do not read credential material or publish
local identities/paths. Stop and review if live lock or active workload.
A dedicated coordination-only root is preferred long-term, separating
lock/PAUSE from evidence DB, mailbox, and any application credentials.
Existing frozen harness currently derives execution.lock and PAUSE from
its resource root; moving either silently would break mutual exclusion.
Any change to that contract needs a separately reviewed harness change
and synchronized migration, with old clients quiesced. Alternative is
a protected shared root using narrowly scoped Windows access, after
demonstrating both identities can coordinate but cannot alter unrelated
evidence. No choice authorized yet; compare after local inventory.
Validate ACL changes on disposable state and test under actual
non-elevated identities before any live migration. Recovery must persist
across restart and prohibit auto-reaping uncertain locks. No state ACL,
service account, model, firewall or listener changes in this checkpoint.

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

## Native shared-state compatibility candidate

Consumer harness operator reported 223/223 passing at its gated launcher
and standalone retirement checkpoint. Native SharedState now accepts only
an explicit existing coordination root, deployment ID and expected
fingerprint, matching coordination.v1 ASCII bytes, canonical root/file
identity, execution.lock and PAUSE semantics, and RECOVERY_REQUIRED.
No consumer data root is required. Synthetic core checks durable inhibition
before acquisition and dispatch; uncertain completion/identity/cleanup or
interruption attempts persistent marker creation while retaining the lock
where possible and latching locally. Marker write failure cannot guarantee
cross-process inhibition if the lock is also lost. Legacy disposable smoke
State remains available unchanged in persistent behavior. Twelve extra
fake-runtime tests (79 total expected). No shared smoke CLI or persistent
listener enabled; no real inference. Separate implementation copies require
actual cross-repository process compatibility tests and restricted-identity
proof before activation. No automatic marker clearing or migration.
