"""Finite loopback-only HTTP smoke transport. Not a production HTTP server."""
import socket
import time
from http import HTTPStatus

from api_contract import Response, response

HEADER_LIMIT = 4096
READ_SECONDS = 2.0
WRITE_SECONDS = 2.0
CLOSE_DRAIN_SECONDS = 0.5
CLOSE_DRAIN_BYTES = 4096


class Rejected(Exception):
    def __init__(self, status, reason):
        self.result = response(status, "denied", reason)


def receive(conn, count, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise Rejected(408, "read_deadline")
    conn.settimeout(remaining)
    try:
        data = conn.recv(count)
    except TimeoutError:
        raise Rejected(408, "read_deadline") from None
    if not data:
        raise Rejected(400, "incomplete_request")
    return data


def read_head(conn, deadline):
    data = bytearray()
    while True:
        end = data.find(b"\r\n\r\n")
        if end >= 0:
            if end + 4 > HEADER_LIMIT:
                raise Rejected(431, "headers_too_large")
            break
        if len(data) >= HEADER_LIMIT:
            raise Rejected(431, "headers_too_large")
        data.extend(receive(conn, min(1024, HEADER_LIMIT - len(data)), deadline))
    try:
        lines = bytes(data[:end]).decode("ascii").split("\r\n")
        parts = lines[0].split(" ")
        if (len(parts) != 3 or parts[2] != "HTTP/1.1"
                or any(not p or any(ord(c) <= 32 or ord(c) >= 127 for c in p)
                       for p in parts)):
            raise ValueError()
        fields = []
        for line in lines[1:]:
            if not line or line[0].isspace() or ":" not in line:
                raise ValueError()
            name, value = line.split(":", 1)
            fields.append((name, value.strip(" ")))
        return parts[0], parts[1], fields, bytes(data[end + 4:])
    except ValueError:
        raise Rejected(400, "invalid_http") from None


def exchange(conn, api, read_seconds):
    deadline = time.monotonic() + read_seconds
    try:
        method, target, headers, body = read_head(conn, deadline)
        hosts = [value for name, value in headers if name.lower() == "host"]
        if hosts != ["127.0.0.1:" + str(conn.getsockname()[1])]:
            raise Rejected(400, "invalid_host")
        size = api.preflight(method, target, headers)
        if type(size) is Response:
            return size  # Never intentionally read rejected request bodies.
        if len(body) > size:
            raise Rejected(400, "extra_bytes")
        while len(body) < size:
            body += receive(conn, size - len(body), deadline)
        if time.monotonic() >= deadline:
            raise Rejected(408, "read_deadline")
        return api.handle(method, target, headers, body)
    except Rejected as exc:
        return exc.result


def write_response(conn, result):
    head = (
        f"HTTP/1.1 {result.status} {HTTPStatus(result.status).phrase}\r\n"
        "Content-Type: application/json\r\n"
        f"Content-Length: {len(result.body)}\r\n"
        "Connection: close\r\n"
        "Cache-Control: no-store\r\n"
        "X-Content-Type-Options: nosniff\r\n"
    )
    if result.status == 405:
        head += "Allow: POST\r\n"
    if result.status == 401:
        head += "WWW-Authenticate: Bearer\r\n"
    conn.settimeout(WRITE_SECONDS)
    conn.sendall(head.encode("ascii") + b"\r\n" + result.body)


def finish_connection(conn):
    """Best-effort graceful send shutdown and bounded discard, not parsing."""
    try:
        conn.shutdown(socket.SHUT_WR)
        deadline = time.monotonic() + CLOSE_DRAIN_SECONDS
        remaining_bytes = CLOSE_DRAIN_BYTES
        while remaining_bytes > 0:
            remaining_time = deadline - time.monotonic()
            if remaining_time <= 0:
                break
            conn.settimeout(remaining_time)
            chunk = conn.recv(min(1024, remaining_bytes))
            if not chunk:
                break
            remaining_bytes -= len(chunk)
    except OSError:
        # Peer disconnected, timed out or reset. Never wait indefinitely.
        pass


class LoopbackOnce:
    """One accepted connection, ephemeral port, no persistent listener or queue.

    Intended only for controlled synthetic tests with a trusted fake core.
    Socket budgets do not bound runtime execution; no live adapter is wired.
    """
    def __init__(self, api, read_seconds=READ_SECONDS):
        if not 0 < read_seconds <= READ_SECONDS:
            raise ValueError("invalid read budget")
        self.api = api
        self.read_seconds = read_seconds
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.used = False
        try:
            self.listener.bind(("127.0.0.1", 0))
            self.listener.listen(1)
            self.listener.settimeout(3.0)
            self.port = self.listener.getsockname()[1]
        except BaseException:
            self.listener.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.listener.close()

    def serve_once(self):
        if self.used:
            raise RuntimeError("one connection only")
        self.used = True
        try:
            conn, peer = self.listener.accept()
        finally:
            self.listener.close()
        with conn:
            if peer[0] != "127.0.0.1":
                return
            try:
                result = exchange(conn, self.api, self.read_seconds)
                write_response(conn, result)
                finish_connection(conn)
            except OSError:
                # Disconnected peers cannot be sent an error; do not log bytes.
                return
