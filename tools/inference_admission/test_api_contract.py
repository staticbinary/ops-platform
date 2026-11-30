"""Pure request contract and real core integration, all with temporary state."""
import json
import secrets
import unittest

from admission import Result
from api_contract import PATH, SyntheticAPI
import test_admission as fixtures
from pathlib import Path
import tempfile
from admission import Admission, State

REQUEST = fixtures.REQUEST

class Stub:
    def __init__(self):
        self.calls = []
        self.result = Result("accepted", "completed")

    def run(self, body):
        self.calls.append(body)
        return self.result


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.token = secrets.token_hex(32)
        self.core = Stub()
        self.api = SyntheticAPI(self.core, self.token)

    def headers(self, body=REQUEST):
        return [("Authorization", "Bearer " + self.token),
                ("Content-Type", "application/json"),
                ("Content-Length", str(len(body)))]

    def call(self, status, reason, method="POST", path=PATH, headers=None,
             body=REQUEST, calls=0):
        r = self.api.handle(method, path, self.headers(body) if headers is None
                            else headers, body)
        self.assertEqual(r.status, status)
        self.assertEqual(json.loads(r.body)["reason"], reason)
        self.assertNotIn(self.token.encode(), r.body)
        self.assertEqual(len(self.core.calls), calls)
        return r

    def test_success(self):
        self.call(200, "completed", calls=1)

    def test_exact_path(self):
        for path in ("/", "/v1/synthetic/", "/v1/synthetic?x=1", "/api/generate",
                     "/api/pull", "http://localhost/v1/synthetic", "/v1/%73ynthetic"):
            self.call(404, "not_found", path=path)

    def test_method(self):
        for method in ("GET", "HEAD", "DELETE", "PUT", "OPTIONS"):
            self.call(405, "method_not_allowed", method=method)

    def test_auth(self):
        for auth in ("", "Bearer " + "b"*64, "Basic " + self.token,
                     "Bearer " + self.token + " ", "Bearer " + "x"*64):
            headers = self.headers()
            headers[0] = ("Authorization", auth)
            self.call(401, "unauthorized", headers=headers)
        self.call(401, "unauthorized", headers=self.headers()[1:])

    def test_duplicate_and_invalid_headers(self):
        for extra in (("authorization", "Bearer " + self.token),
                      ("content-length", "1"), ("X-Bad", "a\r\nb"),
                      ("Bad Header", "x"), ("X-Large", "x"*4096)):
            self.call(400, "invalid_headers", headers=self.headers()+[extra])
        self.call(400, "invalid_headers", headers=dict(self.headers()))
        self.call(400, "invalid_headers", headers=self.headers()+[
            ("X-"+str(i), "x") for i in range(30)])

    def test_framing(self):
        for name in ("Transfer-Encoding", "Content-Encoding", "Expect", "Upgrade", "Trailer"):
            self.call(400, "unsupported_framing", headers=self.headers()+[(name, "x")])

    def test_content_type(self):
        headers = self.headers()
        headers[1] = ("Content-Type", "text/plain")
        self.call(415, "unsupported_content_type", headers=headers)

    def test_length(self):
        self.call(411, "length_required", headers=self.headers()[:-1])
        for value in ("-1", "01", "+1", " 1", "1,1", "1.0", "99999999999"):
            self.call(400, "invalid_length", headers=self.headers()[:-1]+[
                ("Content-Length", value)])
        self.call(400, "length_mismatch", headers=self.headers()[:-1]+[
            ("Content-Length", "1")])
        self.call(413, "request_too_large", body=b"x"*1025)
        self.call(413, "request_too_large", headers=self.headers()[:-1]+[
            ("Content-Length", "1025")])

    def test_policy_status(self):
        for n, (outcome, reason, status) in enumerate((
            ("denied", "invalid_request", 400),
            ("denied", "busy", 429),
            ("denied", "paused", 503),
            ("denied", "gpu_denied", 503),
            ("recovery_required", "recovery_latched", 503)), 1):
            self.core.result = Result(outcome, reason)
            self.call(status, reason, calls=n)

    def test_sanitized_unknown_results(self):
        self.core.result = Result("accepted", "sensitive string")
        r = self.call(503, "internal_failure", calls=1)
        self.assertNotIn(b"sensitive", r.body)

    def test_internal_exception_sanitized(self):
        def fail(body):
            raise RuntimeError("sensitive string")
        self.core.run = fail
        r = self.call(503, "internal_failure")
        self.assertNotIn(b"sensitive", r.body)

    def test_invalid_local_key(self):
        for token in ("", "a"*63, "A"*64, None):
            with self.assertRaises(ValueError):
                SyntheticAPI(self.core, token)

    def test_real_core_synthetic_only(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            runtime = fixtures.Fake()
            core = Admission(State(root), runtime, fixtures.DIGEST, lambda: 100)
            api = SyntheticAPI(core, self.token)
            def send(body):
                return api.handle("POST", PATH, self.headers(body), body)
            self.assertEqual(send(REQUEST).status, 200)
            self.assertEqual(runtime.calls, 1)
            self.assertFalse((root/"execution.lock").exists())
            self.assertEqual(send(b'{"prompt":"x"}').status, 400)
            (root/"PAUSE").touch()
            self.assertEqual(send(REQUEST).status, 503)
            self.assertEqual(runtime.calls, 1)
            self.assertFalse((root/"execution.lock").exists())


if __name__ == "__main__":
    unittest.main()
