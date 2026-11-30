import json
from dataclasses import replace
from pathlib import Path
import tempfile
import threading
import unittest

from admission import Admission, Completion, DEVICE, MODEL, Result, Snapshot, State, assess

DIGEST = "a" * 64
REQUEST = json.dumps({"version": 1, "operation": "synthetic", "model": MODEL}).encode()


class Fake:
    def __init__(self):
        self.snapshot = Snapshot(100, DEVICE, 1586, 16303, 4, 42, 30435, 14869, 0, DIGEST)
        self.calls = 0
        self.before = lambda: None
        self.during = lambda: Completion(True, True)

    def observe(self):
        self.before()
        return self.snapshot

    def execute_synthetic(self, deadline):
        self.calls += 1
        return self.during()


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.state = State(self.root)
        self.runtime = Fake()
        self.now = 100
        self.admission = Admission(self.state, self.runtime, DIGEST, lambda: self.now)

    def run_case(self, expected, retained=False, calls=0, raw=REQUEST):
        self.assertEqual(self.admission.run(raw), expected)
        self.assertEqual(self.state.lock.exists(), retained)
        self.assertEqual(self.runtime.calls, calls)

    def test_success(self):
        self.run_case(Result("accepted", "completed"), calls=1)

    def test_pause(self):
        (self.root / "PAUSE").touch()
        self.run_case(Result("denied", "paused"))

    def test_pause_during_observation(self):
        self.runtime.before = lambda: (self.root / "PAUSE").touch()
        self.run_case(Result("denied", "paused"))

    def test_existing_lock_untouched(self):
        self.state.lock.mkdir()
        marker = self.state.lock / "existing"
        marker.touch()
        self.run_case(Result("denied", "busy"), retained=True)
        self.assertTrue(marker.exists())

    def test_invalid_requests(self):
        for raw in (b"", b"x"*1025, b"{", b"\xff", b"[]",
                    b'{"version":1,"version":1,"operation":"synthetic","model":"gemma4:12b"}',
                    b'{"version":true,"operation":"synthetic","model":"gemma4:12b"}',
                    b'{"version":1,"operation":"synthetic","model":"other"}',
                    b'{"version":1,"operation":"generate","model":"gemma4:12b"}',
                    b'{"version":1,"operation":"synthetic","model":"gemma4:12b","prompt":"x"}'):
            with self.subTest(raw=raw[:50]):
                self.run_case(Result("denied", "invalid_request"), raw=raw)

    def test_denial_matrix(self):
        base = self.runtime.snapshot
        for changes, reason in (
            ({"used_mib": 5304}, "gpu_denied"),
            ({"utilization_pct": 25.1}, "gpu_denied"),
            ({"temperature_c": 75}, "gpu_denied"),
            ({"ram_available_mib": 12287}, "ram_denied"),
            ({"commit_available_mib": 12287}, "commit_denied"),
            ({"observed_at": 94.9}, "telemetry_stale"),
            ({"observed_at": 100.1}, "telemetry_stale"),
            ({"temperature_c": float("nan")}, "telemetry_invalid"),
            ({"used_mib": float("inf")}, "telemetry_invalid"),
            ({"resident_count": True}, "telemetry_invalid"),
            ({"used_mib": -1}, "telemetry_invalid"),
            ({"model_digest": "b"*64}, "model_mismatch"),
            ({"device": "other"}, "device_mismatch"),
            ({"resident_count": 1}, "model_resident"),
        ):
            with self.subTest(changes=changes):
                self.runtime.snapshot = replace(base, **changes)
                self.run_case(Result("denied", reason))

    def test_threshold_edges(self):
        self.runtime.snapshot = replace(self.runtime.snapshot, used_mib=5303,
            utilization_pct=25, temperature_c=74.9, ram_available_mib=12288,
            commit_available_mib=12288, observed_at=95)
        self.run_case(Result("accepted", "completed"), calls=1)

    def test_probe_failure(self):
        def fail():
            raise RuntimeError("private detail")
        self.runtime.before = fail
        self.run_case(Result("denied", "runtime_unavailable"))

    def test_pre_dispatch_deadline(self):
        def advance():
            self.now = 130
            self.runtime.snapshot = replace(self.runtime.snapshot, observed_at=130)
        self.runtime.before = advance
        self.run_case(Result("denied", "deadline"))

    def test_timeout_retains_lock(self):
        def fail():
            raise TimeoutError("private detail")
        self.runtime.during = fail
        self.run_case(Result("recovery_required", "execution_uncertain"), retained=True, calls=1)
        self.run_case(Result("recovery_required", "recovery_latched"), retained=True, calls=1)
        other = Admission(State(self.root), Fake(), DIGEST, lambda: 100)
        self.assertEqual(other.run(REQUEST), Result("denied", "busy"))

    def test_unverified_completion_retains_lock(self):
        self.runtime.during = lambda: Completion(True, False)
        self.run_case(Result("recovery_required", "completion_unverified"), retained=True, calls=1)

    def test_late_completion_retains_lock(self):
        def late():
            self.now = 130
            return Completion(True, True)
        self.runtime.during = late
        self.run_case(Result("recovery_required", "completion_unverified"), retained=True, calls=1)

    def test_cleanup_failure(self):
        def obstruct():
            (self.state.lock / "unexpected").touch()
            return Completion(True, True)
        self.runtime.during = obstruct
        self.run_case(Result("recovery_required", "lock_cleanup_unverified"), retained=True, calls=1)

    def test_concurrent_admission(self):
        entered = threading.Event()
        finish = threading.Event()
        results = []
        def wait():
            entered.set()
            if not finish.wait(5):
                raise TimeoutError()
            return Completion(True, True)
        self.runtime.during = wait
        worker = threading.Thread(target=lambda: results.append(self.admission.run(REQUEST)))
        worker.start()
        try:
            self.assertTrue(entered.wait(5))
            other = Fake()
            second = Admission(State(self.root), other, DIGEST, lambda: 100)
            self.assertEqual(second.run(REQUEST), Result("denied", "busy"))
            self.assertEqual(other.calls, 0)
        finally:
            finish.set()
            worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(results, [Result("accepted", "completed")])
        self.assertFalse(self.state.lock.exists())

    def test_missing_lock_latches_recovery(self):
        def remove():
            self.state.lock.rmdir()
            return Completion(True, True)
        self.runtime.during = remove
        self.run_case(Result("recovery_required", "lock_cleanup_unverified"), calls=1)
        self.run_case(Result("recovery_required", "recovery_latched"), calls=1)

    def test_replaced_lock_not_removed(self):
        def replace_lock():
            self.state.lock.rename(self.root / "old-lock")
            self.state.lock.mkdir()
            return Completion(True, True)
        self.runtime.during = replace_lock
        self.run_case(Result("recovery_required", "lock_cleanup_unverified"), retained=True, calls=1)
        self.assertTrue((self.root / "old-lock").is_dir())
        self.run_case(Result("recovery_required", "recovery_latched"), retained=True, calls=1)

    def test_identity_unknown_after_acquire(self):
        from admission import LockIdentityUnknown
        def acquire():
            self.state.lock.mkdir()
            raise LockIdentityUnknown()
        self.state.acquire = acquire
        self.run_case(Result("recovery_required", "lock_identity_unverified"), retained=True)
        self.run_case(Result("recovery_required", "recovery_latched"), retained=True)

    def test_interruption_retains_lock(self):
        def interrupt():
            raise KeyboardInterrupt()
        self.runtime.during = interrupt
        with self.assertRaises(KeyboardInterrupt):
            self.admission.run(REQUEST)
        self.assertTrue(self.state.lock.exists())
        self.run_case(Result("recovery_required", "recovery_latched"), retained=True, calls=1)

    def test_clock_invalid(self):
        self.now = float("nan")
        self.run_case(Result("denied", "clock_invalid"))

    def test_snapshot_ages_before_dispatch(self):
        values = iter((100, 100, 106))
        self.admission.clock = lambda: next(values)
        self.run_case(Result("denied", "telemetry_stale"))

    def test_missing_state_root(self):
        with self.assertRaises((OSError, ValueError)):
            State(self.root / "missing")

    def test_invalid_digest(self):
        with self.assertRaises(ValueError):
            Admission(self.state, self.runtime, "unknown")


if __name__ == "__main__":
    unittest.main()
