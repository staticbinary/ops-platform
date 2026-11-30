"""Native counterpart to the cooperative evaluation coordination v1 contract.

No evaluation data path, network I/O, provisioning or automatic recovery.
Protocol compatibility with the consumer harness must be tested separately.
"""
import hashlib
from pathlib import Path
import re
import stat

from admission import State

CONTRACT = "coordination.v1"
RECOVERY = "RECOVERY_REQUIRED"
ID = re.compile(r"[0-9a-f]{32}", re.ASCII)


def identity(path, directory=True):
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if (not expected(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not info.st_ino):
        raise OSError("unsafe coordination object")
    return info.st_dev, info.st_ino


def canonical_root(value):
    p = Path(value)
    if not p.is_absolute() or p.resolve(strict=True) != p:
        raise ValueError("canonical existing directory required")
    for parent in reversed(p.parents):
        identity(parent)
    identity(p)
    return p


def present(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def contract_bytes(deployment_id):
    if type(deployment_id) is not str or not ID.fullmatch(deployment_id):
        raise ValueError("invalid deployment identity")
    return ("staticops-coordination-v1\n" + deployment_id + "\n").encode("ascii")


class SharedState(State):
    """Only the protected coordination root is required, not consumer data."""
    def __init__(self, root, deployment_id, expected_binding):
        if type(expected_binding) is not str or not re.fullmatch(r"[0-9a-f]{64}", expected_binding):
            raise ValueError("explicit deployment fingerprint required")
        super().__init__(canonical_root(root))
        self.expected = contract_bytes(deployment_id)
        self.contract_identity = identity(self.root / CONTRACT, directory=False)
        self.expected_binding = expected_binding
        self.recovery_latched = False
        self.verify_root()

    def verify_root(self):
        if canonical_root(self.root) != self.root or identity(self.root) != self.identity:
            raise OSError("coordination root changed")
        path = self.root / CONTRACT
        if identity(path, directory=False) != self.contract_identity:
            raise OSError("coordination contract changed")
        with path.open("rb") as f:
            actual = f.read(len(self.expected) + 1)
        if actual != self.expected or identity(path, directory=False) != self.contract_identity:
            raise ValueError("coordination contract mismatch")
        material = self.expected + repr((self.identity, self.contract_identity)).encode("ascii")
        if hashlib.sha256(material).hexdigest() != self.expected_binding:
            raise ValueError("coordination fingerprint mismatch")

    def recovery_required(self):
        self.verify_root()
        return self.recovery_latched or present(self.root / RECOVERY)

    def mark_recovery(self):
        self.recovery_latched = True
        self.verify_root()
        try:
            (self.root / RECOVERY).mkdir()
        except FileExistsError:
            pass
        if not present(self.root / RECOVERY):
            raise OSError("recovery marker unverified")

    def release(self, owned):
        self.verify_owned(owned)
        if self.recovery_required():
            raise OSError("recovery inhibits release")
        self.lock.rmdir()
