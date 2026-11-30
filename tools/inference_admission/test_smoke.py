"""Combined smoke runner tests: fake observations, real temporary loopback."""
from dataclasses import replace
import time
import unittest

from admission import DEVICE, Snapshot
from smoke import smoke

DIGEST = "a"*64


def snapshot():
    return Snapshot(time.monotonic(), DEVICE, 1456, 16303, 2, 41,
                    29933, 14541, 0, DIGEST)


class SmokeTests(unittest.TestCase):
    def test_integrated_success(self):
        report = smoke(snapshot, DIGEST)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["synthetic_calls"], 1)
        self.assertEqual(report["observations"], 1)
        self.assertTrue(report["temporary_busy_lock_preserved"])
        self.assertTrue(report["temporary_lock_clean"])

    def test_integrated_resource_denial(self):
        report = smoke(lambda: replace(snapshot(), commit_available_mib=100), DIGEST)
        self.assertEqual(report["status"], "resource_denied")
        self.assertEqual(report["cases"]["observed_synthetic"]["reason"], "commit_denied")
        self.assertEqual(report["synthetic_calls"], 0)

    def test_integrated_observation_failure(self):
        def unavailable():
            raise OSError("private detail")
        report = smoke(unavailable, DIGEST)
        self.assertEqual(report["status"], "resource_denied")
        self.assertEqual(report["cases"]["observed_synthetic"]["reason"], "runtime_unavailable")
        self.assertEqual(report["synthetic_calls"], 0)

    def test_invalid_digest(self):
        with self.assertRaises(ValueError):
            smoke(snapshot, "bad")


if __name__ == "__main__":
    unittest.main()
