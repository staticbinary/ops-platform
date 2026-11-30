"""One-shot read-only Windows telemetry. No admission lock or execution adapter."""
import argparse
import csv
import ctypes
from dataclasses import asdict
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.request

from admission import MODEL, Snapshot, assess, valid_digest

MAX_JSON_BYTES = 262144
PROBE_TIMEOUT = 3
MIB = 1048576
URLS = {
    "tags": "http://127.0.0.1:11434/api/tags",
    "ps": "http://127.0.0.1:11434/api/ps",
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("redirect refused")


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def read_ollama(endpoint):
    # Fixed GET endpoints, no user-controlled destination or proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    req = urllib.request.Request(URLS[endpoint], headers={"Accept": "application/json"})
    with opener.open(req, timeout=PROBE_TIMEOUT) as response:
        if response.status != 200:
            raise ValueError("unexpected status")
        raw = response.read(MAX_JSON_BYTES + 1)
        if len(raw) > MAX_JSON_BYTES:
            raise ValueError("inventory too large")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def parse_gpu(raw):
    rows = list(csv.reader(raw.splitlines(), skipinitialspace=True))
    if len(rows) != 1 or len(rows[0]) != 5:
        raise ValueError("expected exactly one GPU")
    name, used, total, util, temp = rows[0]
    return name.strip(), float(used), float(total), float(util), float(temp)


def read_gpu(executable):
    path = Path(executable)
    if not path.is_absolute() or not path.is_file() or path.name.lower() != "nvidia-smi.exe":
        raise ValueError("trusted absolute nvidia-smi.exe path required")
    output = subprocess.run(
        [str(path), "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu",
         "--format=csv,noheader,nounits"],
        shell=False, capture_output=True, check=True, timeout=PROBE_TIMEOUT,
        encoding="utf-8", errors="strict")
    if len(output.stdout) > 4096:
        raise ValueError("unexpected GPU output size")
    return parse_gpu(output.stdout)


def read_memory():
    if os.name != "nt":
        raise OSError("Windows only")

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
            (key, ctypes.c_uint64) for key in
            ("total", "avail", "page_total", "page_avail",
             "virtual_total", "virtual_avail", "extended")]

    class PERFORMANCE_INFORMATION(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint32)] + [
            (key, ctypes.c_size_t) for key in
            ("commit_total", "commit_limit", "commit_peak", "physical_total",
             "physical_available", "system_cache", "kernel_total",
             "kernel_paged", "kernel_nonpaged", "page_size")] + [
            (key, ctypes.c_uint32) for key in ("handle_count", "process_count", "thread_count")]

    mem = MEMORYSTATUSEX()
    mem.length = ctypes.sizeof(mem)
    fn = ctypes.WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx
    fn.argtypes = [ctypes.POINTER(MEMORYSTATUSEX)]
    fn.restype = ctypes.c_int
    if not fn(ctypes.byref(mem)):
        raise OSError("physical memory unavailable")
    perf = PERFORMANCE_INFORMATION()
    perf.cb = ctypes.sizeof(perf)
    fn = ctypes.WinDLL("psapi", use_last_error=True).GetPerformanceInfo
    fn.argtypes = [ctypes.POINTER(PERFORMANCE_INFORMATION), ctypes.c_uint32]
    fn.restype = ctypes.c_int
    if not fn(ctypes.byref(perf), perf.cb):
        raise OSError("commit memory unavailable")
    if (not 0 <= mem.avail <= mem.total or mem.total <= 0
            or not 0 <= mem.page_avail <= mem.page_total or mem.page_total <= 0
            or not 0 <= perf.commit_total <= perf.commit_limit
            or perf.commit_limit <= 0 or perf.page_size <= 0):
        raise ValueError("invalid memory counters")
    system_commit = (perf.commit_limit - perf.commit_total) * perf.page_size
    # Do not weaken the existing process-visible commit threshold.
    return mem.avail / MIB, min(mem.page_avail, system_commit) / MIB


def model_rows(value):
    if type(value) is not dict or type(value.get("models")) is not list:
        raise ValueError("invalid model inventory")
    rows = value["models"]
    if len(rows) > 100 or any(type(row) is not dict for row in rows):
        raise ValueError("invalid model rows")
    return rows


def collect(gpu, memory, inventory, clock=time.monotonic):
    # Stamp before the oldest probe; do not freshen stale data at the end.
    observed_at = clock()
    name, used, total, util, temp = gpu()
    ram, commit = memory()
    tags = model_rows(inventory("tags"))
    matches = [row for row in tags if row.get("name") == MODEL]
    if len(matches) != 1 or not valid_digest(matches[0].get("digest")):
        raise ValueError("model identity unavailable")
    resident = model_rows(inventory("ps"))
    return Snapshot(observed_at, name, used, total, util, temp, ram, commit,
                    len(resident), matches[0]["digest"])


def observe_report(gpu, memory, inventory, digest, clock=time.monotonic):
    if not valid_digest(digest):
        return {"status": "unavailable", "reason": "invalid_expected_digest"}
    try:
        snapshot = collect(gpu, memory, inventory, clock)
        now = clock()
        reason = assess(snapshot, digest, now)
        report = {"status": "denied" if reason else "eligible",
                  "reason": reason or "resource_checks_passed",
                  "scope": "observation_only",
                  "sample_age_seconds": round(now - snapshot.observed_at, 3),
                  "snapshot": asdict(snapshot)}
        # Reject NaN/Infinity anywhere in the emitted observation.
        json.dumps(report, allow_nan=False)
        return report
    except Exception:
        # Never emit exception text, paths or unfiltered runtime payloads.
        return {"status": "unavailable", "reason": "observation_failed",
                "scope": "observation_only"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nvidia-smi", required=True)
    parser.add_argument("--expected-digest", required=True)
    args = parser.parse_args()
    report = observe_report(lambda: read_gpu(args.nvidia_smi), read_memory,
                            read_ollama, args.expected_digest)
    print(json.dumps(report, indent=2, allow_nan=False))
    return {"eligible": 0, "denied": 2, "unavailable": 3}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
