"""One-shot live-observation + synthetic HTTP integration, disposable state only."""
import argparse
import http.client
import json
from pathlib import Path
import secrets
import tempfile
import threading
import time

from admission import Admission, Completion, MODEL, State, valid_digest
from api_contract import SyntheticAPI, PATH
from loopback import LoopbackOnce
from telemetry import collect, read_gpu, read_memory, read_ollama


class ObservationOnlyRuntime:
    def __init__(self, observe):
        self._observe = observe
        self.observations = 0
        self.synthetic_calls = 0

    def observe(self):
        self.observations += 1
        return self._observe()

    def execute_synthetic(self, deadline):
        # Intentionally no I/O, inference, or call into Ollama.
        self.synthetic_calls += 1
        return Completion(True, True)


def exchange(api, token):
    errors = []
    with LoopbackOnce(api) as transport:
        def worker():
            try:
                transport.serve_once()
            except Exception:
                errors.append("transport_failed")
        thread = threading.Thread(target=worker)
        thread.start()
        client = http.client.HTTPConnection("127.0.0.1", transport.port, timeout=15)
        try:
            body = json.dumps({"version": 1, "operation": "synthetic", "model": MODEL})
            client.request("POST", PATH, body=body, headers={
                "Authorization": "Bearer " + token, "Content-Type": "application/json",
                "Connection": "close"})
            reply = client.getresponse()
            raw = reply.read(1025)
            if len(raw) > 1024:
                raise ValueError("response size")
            status, result = reply.status, json.loads(raw)
        finally:
            client.close()
            thread.join()
        if errors:
            raise RuntimeError("transport failed")
    return {"http_status": status, **result}


def smoke(observe, digest):
    if not valid_digest(digest):
        raise ValueError("invalid configured digest")
    started = time.monotonic()
    runtime = ObservationOnlyRuntime(observe)
    token = secrets.token_hex(32)
    with tempfile.TemporaryDirectory(prefix="staticops-admission-smoke-") as folder:
        root = Path(folder).resolve()
        api = SyntheticAPI(Admission(State(root), runtime, digest), token)
        cases = {}
        wrong = ("0" if token[0] != "0" else "1") + token[1:]
        cases["unauthorized"] = exchange(api, wrong)
        (root / "PAUSE").touch()
        cases["paused"] = exchange(api, token)
        (root / "PAUSE").unlink()
        (root / "execution.lock").mkdir()
        cases["busy"] = exchange(api, token)
        preserved = (root / "execution.lock").is_dir()
        (root / "execution.lock").rmdir()  # This marker belongs to this disposable test.
        cases["observed_synthetic"] = exchange(api, token)
        clean = not (root / "execution.lock").exists()
        control_ok = (cases["unauthorized"]["http_status"] == 401
                      and cases["unauthorized"]["reason"] == "unauthorized"
                      and cases["paused"]["http_status"] == 503
                      and cases["paused"]["reason"] == "paused"
                      and cases["busy"]["http_status"] == 429
                      and cases["busy"]["reason"] == "busy" and preserved
                      and runtime.observations == 1 and clean)
        last = cases["observed_synthetic"]
        if (control_ok and last["http_status"] == 200
                and last["reason"] == "completed" and runtime.synthetic_calls == 1):
            outcome = "passed"
        elif (control_ok and last["http_status"] == 503
              and last["outcome"] == "denied" and runtime.synthetic_calls == 0):
            outcome = "resource_denied"
        else:
            outcome = "failed"
        report = {"status": outcome, "scope": "live_observation_synthetic_execution",
                  "cases": cases, "observations": runtime.observations,
                  "synthetic_calls": runtime.synthetic_calls,
                  "temporary_busy_lock_preserved": preserved,
                  "temporary_lock_clean": clean,
                  "elapsed_seconds": round(time.monotonic() - started, 3)}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nvidia-smi", required=True)
    parser.add_argument("--expected-digest", required=True)
    args = parser.parse_args()
    try:
        report = smoke(lambda: collect(lambda: read_gpu(args.nvidia_smi),
                                      read_memory, read_ollama), args.expected_digest)
    except Exception:
        report = {"status": "failed", "reason": "smoke_unavailable"}
    print(json.dumps(report, indent=2, allow_nan=False))
    return {"passed": 0, "resource_denied": 2, "failed": 3}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
