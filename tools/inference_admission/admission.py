"""Phase B.1 synthetic admission policy. No network or Ollama adapter."""
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import stat
import threading
import time

MODEL = "gemma4:12b"
DEVICE = "NVIDIA GeForce RTX 5070 Ti"
MAX_REQUEST_BYTES = 1024
MAX_SAMPLE_AGE = 5.0
DEADLINE_SECONDS = 30.0


@dataclass(frozen=True)
class Snapshot:
    observed_at: float
    device: str
    used_mib: float
    total_mib: float
    utilization_pct: float
    temperature_c: float
    ram_available_mib: float
    commit_available_mib: float
    resident_count: int
    model_digest: str


@dataclass(frozen=True)
class Result:
    outcome: str
    reason: str


@dataclass(frozen=True)
class Completion:
    # Only synthetic runtime is currently implemented in tests. A future
    # real adapter must establish termination AND unload, not just HTTP success.
    terminated: bool
    unloaded: bool


def valid_digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def parse_request(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate field")
            result[key] = value
        return result

    if type(raw) is not bytes or not 0 < len(raw) <= MAX_REQUEST_BYTES:
        raise ValueError("request size")
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    if (type(value) is not dict or set(value) != {"version", "operation", "model"}
            or type(value["version"]) is not int or value["version"] != 1
            or type(value["operation"]) is not str or value["operation"] != "synthetic"
            or type(value["model"]) is not str or value["model"] != MODEL):
        raise ValueError("request contract")
    return value


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def assess(snapshot, digest, now):
    if type(snapshot) is not Snapshot:
        return "telemetry_invalid"
    s = snapshot
    values = (s.observed_at, now, s.used_mib, s.total_mib,
              s.utilization_pct, s.temperature_c,
              s.ram_available_mib, s.commit_available_mib)
    if not all(finite(v) for v in values):
        return "telemetry_invalid"
    if (not 0 <= s.used_mib <= s.total_mib or s.total_mib <= 0
            or not 0 <= s.utilization_pct <= 100
            or not 0 <= s.temperature_c <= 120
            or min(s.ram_available_mib, s.commit_available_mib) < 0
            or type(s.resident_count) is not int or s.resident_count < 0):
        return "telemetry_invalid"
    if not 0 <= now - s.observed_at <= MAX_SAMPLE_AGE:
        return "telemetry_stale"
    if s.device != DEVICE:
        return "device_mismatch"
    if not valid_digest(s.model_digest) or s.model_digest != digest:
        return "model_mismatch"
    if s.resident_count:
        return "model_resident"
    if s.utilization_pct > 25 or s.temperature_c >= 75 or s.total_mib - s.used_mib < 11000:
        return "gpu_denied"
    if s.ram_available_mib < 12288:
        return "ram_denied"
    if s.commit_available_mib < 12288:
        return "commit_denied"
    return None


def directory_identity(path):
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not info.st_ino):
        raise OSError("unsafe directory identity")
    return info.st_dev, info.st_ino


class LockIdentityUnknown(OSError):
    pass


class State:
    """Cooperative mkdir protocol; NOT a boundary against malicious local writers."""
    def __init__(self, root):
        self.root = Path(root)
        if not self.root.is_absolute() or self.root.resolve(strict=True) != self.root:
            raise ValueError("canonical existing root required")
        self.identity = directory_identity(self.root)
        self.lock = self.root / "execution.lock"

    def verify_root(self):
        if directory_identity(self.root) != self.identity:
            raise OSError("state root changed")

    def recovery_required(self):
        # Legacy disposable smoke state only; shared state overrides this.
        return False

    def mark_recovery(self):
        pass

    def paused(self):
        self.verify_root()
        try:
            (self.root / "PAUSE").lstat()
        except FileNotFoundError:
            return False
        return True

    def acquire(self):
        self.verify_root()
        self.lock.mkdir()  # Same atomic operation as existing evaluation harness.
        # If identity cannot be established, preserve lock for operator review.
        try:
            return directory_identity(self.lock)
        except Exception:
            raise LockIdentityUnknown("new lock identity unverified") from None

    def verify_owned(self, identity):
        self.verify_root()
        if directory_identity(self.lock) != identity:
            raise OSError("lock ownership uncertain")

    def release(self, identity):
        self.verify_owned(identity)
        self.lock.rmdir()  # Never recursively delete or remove pre-existing locks.


class Admission:
    """Synthetic-only policy core. No HTTP server, real inference or active cancellation."""
    def __init__(self, state, runtime, expected_digest, clock=time.monotonic):
        if not valid_digest(expected_digest):
            raise ValueError("exact model digest required")
        self.state = state
        self.runtime = runtime
        self.digest = expected_digest
        self.clock = clock
        # Local latch supplements, but cannot replace, the shared lock.
        self.recovery = threading.Event()

    def latch_recovery(self):
        self.recovery.set()
        try:
            self.state.mark_recovery()
        except Exception:
            # Preserve the lock where possible. Do not leak paths or exceptions
            # to the caller; a failed marker write cannot clear this latch.
            pass

    def run(self, raw):
        try:
            parse_request(raw)
        except (ValueError, RecursionError):
            return Result("denied", "invalid_request")

        if self.recovery.is_set():
            return Result("recovery_required", "recovery_latched")
        try:
            started = self.clock()
            if not finite(started):
                return Result("denied", "clock_invalid")
            if self.state.recovery_required():
                return Result("recovery_required", "recovery_latched")
            if self.state.paused():
                return Result("denied", "paused")
        except Exception:
            return Result("denied", "state_unavailable")
        try:
            owned = self.state.acquire()
        except FileExistsError:
            return Result("denied", "busy")
        except LockIdentityUnknown:
            self.latch_recovery()
            return Result("recovery_required", "lock_identity_unverified")
        except Exception:
            return Result("denied", "state_unavailable")

        # Release on known pre-dispatch refusal, or explicitly safe completion.
        # Once execution is attempted, all uncertain paths retain the lock.
        safe = True
        result = Result("denied", "runtime_unavailable")
        try:
            deadline = started + DEADLINE_SECONDS
            if self.recovery.is_set() or self.state.recovery_required():
                result = Result("recovery_required", "recovery_latched")
            elif self.state.paused():
                result = Result("denied", "paused")
            else:
                snapshot = self.runtime.observe()
                now = self.clock()
                reason = assess(snapshot, self.digest, now)
                if reason:
                    result = Result("denied", reason)
                elif now >= deadline:
                    result = Result("denied", "deadline")
                elif self.state.recovery_required():
                    result = Result("recovery_required", "recovery_latched")
                elif self.state.paused():
                    result = Result("denied", "paused")
                else:
                    self.state.verify_owned(owned)
                    dispatch_at = self.clock()
                    if not finite(dispatch_at) or dispatch_at < now:
                        result = Result("denied", "clock_invalid")
                    elif dispatch_at >= deadline:
                        result = Result("denied", "deadline")
                    elif assess(snapshot, self.digest, dispatch_at):
                        result = Result("denied", assess(snapshot, self.digest, dispatch_at))
                    elif self.state.recovery_required():
                        result = Result("recovery_required", "recovery_latched")
                    elif self.state.paused():
                        result = Result("denied", "paused")
                    else:
                        safe = False
                        completion = self.runtime.execute_synthetic(deadline)
                        finished = self.clock()
                        if (type(completion) is Completion
                                and completion.terminated is True
                                and completion.unloaded is True
                                and finite(finished) and dispatch_at <= finished < deadline):
                            safe = True
                            result = Result("accepted", "completed")
                        else:
                            result = Result("recovery_required", "completion_unverified")
        except Exception:
            result = (Result("denied", "runtime_unavailable") if safe else
                      Result("recovery_required", "execution_uncertain"))
        finally:
            if not safe:
                # Includes interruption via BaseException, even if it propagates.
                self.latch_recovery()
            else:
                try:
                    self.state.release(owned)
                except Exception:
                    self.latch_recovery()
                    result = Result("recovery_required", "lock_cleanup_unverified")
        return result
