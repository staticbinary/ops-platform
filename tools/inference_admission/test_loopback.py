"""Actual ephemeral loopback exchanges; fake runtime and temporary state only."""
import http.client
import json
from pathlib import Path
import secrets
import socket
import tempfile
import threading
import time
import unittest

from admission import Admission, State
from api_contract import SyntheticAPI, PATH
from loopback import LoopbackOnce, finish_connection, CLOSE_DRAIN_BYTES
from unittest.mock import Mock
import test_admission as fixtures


class LoopbackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.fake = fixtures.Fake()
        self.core = Admission(State(self.root), self.fake, fixtures.DIGEST, lambda: 100)
        self.token = secrets.token_hex(32)
        self.api = SyntheticAPI(self.core, self.token)

    def wire(self, port, body=fixtures.REQUEST, extra=b"", token=None, path=PATH):
        token = self.token if token is None else token
        return (
            f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
            f"Authorization: Bearer {token}\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\n"
        ).encode() + extra + b"\r\n" + body

    def transact(self, build, expected, reason, calls=0, read_seconds=2):
        errors = []
        with LoopbackOnce(self.api, read_seconds) as server:
            def worker():
                try:
                    server.serve_once()
                except Exception as exc:
                    errors.append(type(exc).__name__)
            t = threading.Thread(target=worker)
            t.start()
            try:
                with socket.create_connection(("127.0.0.1", server.port), timeout=3) as sock:
                    sock.settimeout(4)
                    sock.sendall(build(server.port))
                    result = http.client.HTTPResponse(sock)
                    result.begin()
                    self.assertEqual(result.status, expected)
                    self.assertEqual(result.getheader("Connection"), "close")
                    self.assertEqual(result.getheader("Cache-Control"), "no-store")
                    raw = result.read()
                    self.assertEqual(json.loads(raw)["reason"], reason)
                    self.assertNotIn(self.token.encode(), raw)
                    result.close()
            finally:
                t.join(5)
            self.assertFalse(t.is_alive())
            self.assertEqual(errors, [])
            self.assertTrue(server.used)
            with self.assertRaises(RuntimeError):
                server.serve_once()
        self.assertEqual(self.fake.calls, calls)
        self.assertFalse((self.root / "execution.lock").exists())

    def test_accepted(self):
        self.transact(self.wire, 200, "completed", calls=1)

    def test_bad_token(self):
        self.transact(lambda p: self.wire(p, token="b"*64), 401, "unauthorized")

    def test_exact_path(self):
        self.transact(lambda p: self.wire(p, path="/api/generate"), 404, "not_found")

    def test_pause(self):
        (self.root / "PAUSE").touch()
        self.transact(self.wire, 503, "paused")

    def test_duplicate_length(self):
        self.transact(lambda p: self.wire(p, extra=b"Content-Length: 1\r\n"),
                      400, "invalid_headers")

    def test_oversized_declaration_without_body(self):
        self.transact(lambda p: self.wire(p).replace(
            f"Content-Length: {len(fixtures.REQUEST)}".encode(), b"Content-Length: 1025"
        ).split(b"\r\n\r\n")[0] + b"\r\n\r\n", 413, "request_too_large")

    def test_oversized_headers(self):
        self.transact(lambda p: b"POST /v1/synthetic HTTP/1.1\r\nX: " + b"x"*4096,
                      431, "headers_too_large")

    def test_rejected_large_body_discarded(self):
        self.transact(lambda p: self.wire(p, body=b"x"*2048, token="b"*64),
                      401, "unauthorized")

    def test_close_discard_byte_cap(self):
        conn = Mock()
        conn.recv.side_effect = lambda count: b"x"*count
        finish_connection(conn)
        conn.shutdown.assert_called_once_with(socket.SHUT_WR)
        self.assertEqual(sum(call.args[0] for call in conn.recv.call_args_list),
                         CLOSE_DRAIN_BYTES)

    def test_close_discard_timeout(self):
        conn = Mock()
        conn.recv.side_effect = TimeoutError()
        finish_connection(conn)
        conn.recv.assert_called_once()

    def test_invalid_host(self):
        self.transact(lambda p: self.wire(p).replace(b"Host: 127.0.0.1:", b"Host: other:"),
                      400, "invalid_host")

    def test_incomplete_body_deadline(self):
        self.transact(lambda p: self.wire(p)[:-1], 408, "read_deadline", read_seconds=0.2)

    def test_reject_framing_before_body(self):
        self.transact(lambda p: self.wire(p, extra=b"Transfer-Encoding: chunked\r\n"
                    ).split(b"\r\n\r\n")[0] + b"\r\n\r\n", 400, "unsupported_framing")

    def test_folded_header(self):
        self.transact(lambda p: self.wire(p, extra=b" X: folded\r\n"),
                      400, "invalid_http")

    def test_invalid_http_version(self):
        self.transact(lambda p: self.wire(p).replace(b"HTTP/1.1", b"HTTP/1.0", 1),
                      400, "invalid_http")


if __name__ == "__main__":
    unittest.main()
