"""Pure synthetic HTTP contract; no server, socket, or actual inference."""
from dataclasses import dataclass
import hmac
import json
import re

from admission import MAX_REQUEST_BYTES, Result

PATH = "/v1/synthetic"
TOKEN = re.compile(r"[0-9a-f]{64}", re.ASCII)
HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9a-zA-Z-]+", re.ASCII)
MAX_HEADERS = 32
MAX_HEADER_BYTES = 4096

STATUS = {
    "accepted": 200,
    "recovery_required": 503,
}
DENIAL_STATUS = {
    "invalid_request": 400,
    "busy": 429,
    "paused": 503,
    "clock_invalid": 503,
    "state_unavailable": 503,
    "runtime_unavailable": 503,
    "telemetry_invalid": 503,
    "telemetry_stale": 503,
    "device_mismatch": 503,
    "model_mismatch": 503,
    "model_resident": 503,
    "gpu_denied": 503,
    "ram_denied": 503,
    "commit_denied": 503,
    "deadline": 503,
}
RECOVERY_REASONS = frozenset({
    "recovery_latched", "lock_identity_unverified", "completion_unverified",
    "execution_uncertain", "lock_cleanup_unverified",
})


@dataclass(frozen=True)
class Response:
    status: int
    body: bytes


def response(status, outcome, reason):
    return Response(status, json.dumps({"version": 1, "outcome": outcome,
                                        "reason": reason},
                                       separators=(",", ":")).encode("ascii"))


def parse_headers(headers):
    # Transport must preserve duplicate fields; never accept a collapsed dict.
    if type(headers) not in (list, tuple) or len(headers) > MAX_HEADERS:
        raise ValueError("invalid headers")
    fields = {}
    size = 0
    for pair in headers:
        if type(pair) not in (list, tuple) or len(pair) != 2:
            raise ValueError("invalid header")
        name, value = pair
        if type(name) is not str or type(value) is not str:
            raise ValueError("invalid header")
        size += len(name) + len(value) + 4
        if (size > MAX_HEADER_BYTES or not HEADER_NAME.fullmatch(name)
                or any(ord(c) < 32 or ord(c) > 126 for c in value)):
            raise ValueError("invalid header")
        key = name.lower()
        if key in fields:
            raise ValueError("duplicate header")
        fields[key] = value
    return fields


class SyntheticAPI:
    """Transport-neutral contract with injected core and locally supplied key."""
    def __init__(self, admission, token):
        if type(token) is not str or not TOKEN.fullmatch(token):
            raise ValueError("invalid local credential")
        self._token = token.encode("ascii")
        self._admission = admission

    def preflight(self, method, target, headers):
        if target != PATH:
            return response(404, "denied", "not_found")
        if method != "POST":
            return response(405, "denied", "method_not_allowed")
        try:
            fields = parse_headers(headers)
        except ValueError:
            return response(400, "denied", "invalid_headers")
        auth = fields.get("authorization", "")
        if (not auth.startswith("Bearer ") or not TOKEN.fullmatch(auth[7:])
                or not hmac.compare_digest(auth[7:].encode("ascii"), self._token)):
            return response(401, "denied", "unauthorized")
        if any(key in fields for key in ("transfer-encoding", "content-encoding",
                                         "expect", "upgrade", "trailer")):
            return response(400, "denied", "unsupported_framing")
        if fields.get("content-type", "").lower() != "application/json":
            return response(415, "denied", "unsupported_content_type")
        length = fields.get("content-length")
        if length is None:
            return response(411, "denied", "length_required")
        if not re.fullmatch(r"0|[1-9][0-9]{0,9}", length):
            return response(400, "denied", "invalid_length")
        count = int(length)
        if count > MAX_REQUEST_BYTES:
            return response(413, "denied", "request_too_large")
        return count

    def handle(self, method, target, headers, body):
        count = self.preflight(method, target, headers)
        if type(count) is Response:
            return count
        if type(body) is bytes and len(body) > MAX_REQUEST_BYTES:
            return response(413, "denied", "request_too_large")
        if type(body) is not bytes or len(body) != count:
            return response(400, "denied", "length_mismatch")
        try:
            result = self._admission.run(body)
            if type(result) is not Result:
                raise ValueError("invalid result")
            if result.outcome == "denied" and result.reason in DENIAL_STATUS:
                return response(DENIAL_STATUS[result.reason], result.outcome, result.reason)
            if ((result.outcome == "accepted" and result.reason == "completed")
                    or (result.outcome == "recovery_required"
                        and result.reason in RECOVERY_REASONS)):
                return response(STATUS[result.outcome], result.outcome, result.reason)
        except Exception:
            # Never return raw exception, arbitrary result fields or credentials.
            pass
        return response(503, "recovery_required", "internal_failure")
