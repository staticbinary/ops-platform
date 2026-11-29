"""Deterministic synthetic pilot upstream; never accept real inference data."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def respond(self):
        if self.path != "/":
            self.send_error(404)
            return
        if self.headers.get("apikey") is not None:
            self.send_error(400, "Unexpected forwarded credential")
            return
        if self.headers.get("Transfer-Encoding") is not None:
            self.send_error(400, "Chunked request unsupported by fixture")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_error(400)
            return
        if not 0 <= length <= 16384:
            self.send_error(413)
            return
        if length:
            self.rfile.read(length)
        body = json.dumps({"service": "synthetic-upstream", "ok": True,
                           "method": self.command}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = respond
    do_POST = respond

    def log_message(self, fmt, *args):
        pass

if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
