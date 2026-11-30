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
