"""Parent side of bounded extraction: spawns the child with limits and a wall-clock timeout."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[4]


class ExtractionError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Limits:
    max_pages: int = 600
    memory_mb: int = 2048
    cpu_s: int = 300
    timeout_s: int = 360
    max_uncompressed: int = 100 * 1024 * 1024
    max_members: int = 2000


def extract(path: Path, kind: str, limits: Limits) -> dict:
    req = {
        "path": str(path),
        "kind": kind,
        "max_pages": limits.max_pages,
        "memory_mb": limits.memory_mb,
        "cpu_s": limits.cpu_s,
        "max_uncompressed": limits.max_uncompressed,
        "max_members": limits.max_members,
    }
    try:
        proc = subprocess.run(
            [sys.executable, "-E", "-s", "-m", "app.modules.knowledge.extract.child"],
            input=json.dumps(req),
            capture_output=True,
            text=True,
            timeout=limits.timeout_s,
            cwd=BACKEND_DIR,
            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "OMP_NUM_THREADS": "1"},
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ExtractionError("timeout", f"Extraction exceeded {limits.timeout_s}s") from exc
    if proc.returncode != 0 or not proc.stdout:
        # stderr is NOT surfaced (it could echo document content); only the exit status is.
        code = "killed_by_limit" if proc.returncode < 0 else "child_failed"
        raise ExtractionError(code, f"Extraction process ended with status {proc.returncode}")
    out = json.loads(proc.stdout)
    if "error" in out:
        raise ExtractionError(out["error"]["code"], out["error"]["message"])
    return out
