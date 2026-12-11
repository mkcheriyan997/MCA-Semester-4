"""Content-addressed store for preserved original documents (outside Git, under .data/kb).

Files are written once to ``originals/<sha[:2]>/<sha256>``, made read-only, and re-hashed on
every read; a mismatch is reported, never silently served.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path


class ChecksumMismatch(RuntimeError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class OriginalStore:
    def __init__(self, root: Path):
        self.root = Path(root) / "originals"

    def path_for(self, sha256: str) -> Path:
        if len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256):
            raise ValueError("invalid sha256")
        return self.root / sha256[:2] / sha256

    def put(self, data: bytes, expected_sha256: str | None = None) -> str:
        digest = sha256_bytes(data)
        if expected_sha256 is not None and digest != expected_sha256:
            raise ChecksumMismatch("content does not match the expected SHA-256")
        target = self.path_for(digest)
        if target.exists():
            if sha256_file(target) != digest:
                raise ChecksumMismatch("stored original is corrupted")
            return digest
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, 0o444)
            os.replace(tmp, target)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        return digest

    def read_verified(self, sha256: str) -> bytes:
        p = self.path_for(sha256)
        if not p.is_file():
            raise FileNotFoundError("original not present in the store")
        data = p.read_bytes()
        if sha256_bytes(data) != sha256:
            raise ChecksumMismatch("stored original does not match its recorded SHA-256")
        return data

    def verified_path(self, sha256: str) -> Path:
        p = self.path_for(sha256)
        if sha256_file(p) != sha256:
            raise ChecksumMismatch("stored original does not match its recorded SHA-256")
        return p
