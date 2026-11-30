"""No real subprocess, Windows API, network or GPU use in these tests."""
import json
import unittest
from unittest.mock import patch

from admission import DEVICE, MODEL
from telemetry import collect, observe_report, parse_gpu, model_rows, read_ollama, unique

DIGEST = "a" * 64


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.tags = {"models": [{"name": MODEL, "digest": DIGEST}]}
        self.resident = {"models": []}
        self.calls = []
        self.now = 100
        self.gpu = lambda: (DEVICE, 1586, 16303, 4, 42)
        self.memory = lambda: (30435, 14869)

    def inventory(self, endpoint):
        self.calls.append(endpoint)
        return {"tags": self.tags, "ps": self.resident}[endpoint]

    def report(self):
        return observe_report(self.gpu, self.memory, self.inventory, DIGEST, lambda: self.now)

    def test_healthy(self):
        report = self.report()
        self.assertEqual(report["status"], "eligible")
        self.assertEqual(report["scope"], "observation_only")
        self.assertEqual(self.calls, ["tags", "ps"])
        self.assertEqual(report["snapshot"]["model_digest"], DIGEST)

    def test_commit_denied(self):
        self.memory = lambda: (30435, 12287)
        self.assertEqual(self.report()["reason"], "commit_denied")

    def test_resident_denied(self):
        self.resident = {"models": [{"name": MODEL}]}
        self.assertEqual(self.report()["reason"], "model_resident")

    def test_mismatched_digest(self):
        self.tags["models"][0]["digest"] = "b" * 64
        self.assertEqual(self.report()["reason"], "model_mismatch")

    def test_missing_or_duplicate_model(self):
        for rows in ([], [self.tags["models"][0]] * 2, [{"name": MODEL}]):
            self.tags = {"models": rows}
            self.assertEqual(self.report()["status"], "unavailable")

    def test_invalid_inventory(self):
        for value in (None, {}, {"models": None}, {"models": [None]},
                      {"models": [{}] * 101}):
            with self.assertRaises(ValueError):
                model_rows(value)

    def test_stale_oldest_probe(self):
        def gpu():
            self.now = 106
            return DEVICE, 1586, 16303, 4, 42
        self.gpu = gpu
        self.assertEqual(self.report()["reason"], "telemetry_stale")

    def test_invalid_numeric(self):
        self.gpu = lambda: (DEVICE, float("nan"), 16303, 4, 42)
        self.assertEqual(self.report()["status"], "unavailable")

    def test_probe_error_sanitized(self):
        def fail():
            raise OSError("sensitive path")
        self.memory = fail
        report = self.report()
        self.assertEqual(report["status"], "unavailable")
        self.assertNotIn("sensitive", json.dumps(report))

    def test_gpu_parser(self):
        self.assertEqual(parse_gpu(DEVICE + ", 1586, 16303, 4, 42\n"),
                         (DEVICE, 1586, 16303, 4, 42))
        for text in ("", "a,1,2,3", "a,1,2,3,N/A", "a,1,2,3,4\nb,1,2,3,4"):
            with self.assertRaises(ValueError):
                parse_gpu(text)

    def test_duplicate_json_rejected(self):
        with self.assertRaises(ValueError):
            json.loads('{"models":[],"models":[]}', object_pairs_hook=unique)

    def test_unknown_endpoint_no_network(self):
        with patch("urllib.request.build_opener") as opener:
            with self.assertRaises(KeyError):
                read_ollama("generate")
            opener.return_value.open.assert_not_called()

    def test_invalid_digest_no_probes(self):
        report = observe_report(self.gpu, self.memory, self.inventory, "bad")
        self.assertEqual(report["status"], "unavailable")
        self.assertEqual(self.calls, [])

if __name__ == "__main__":
    unittest.main()
