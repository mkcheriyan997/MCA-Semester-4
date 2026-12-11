"""Child-process entry point: ``python -E -s -m app.modules.knowledge.extract.child``.

Reads a JSON request on stdin, applies OS resource limits BEFORE importing any parser, extracts,
and writes one JSON object to stdout. Never writes files; never prints document text to stderr.
"""

from __future__ import annotations

import json
import resource
import sys


def _limit(memory_mb: int, cpu_s: int) -> None:
    resource.setrlimit(resource.RLIMIT_AS, (memory_mb * 1024 * 1024, memory_mb * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 5))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))  # no file writes
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def main() -> int:
    req = json.loads(sys.stdin.read())
    _limit(int(req["memory_mb"]), int(req["cpu_s"]))
    try:
        if req["kind"] == "pdf":
            from app.modules.knowledge.extract import pdf

            out = pdf.extract(req["path"], max_pages=int(req["max_pages"]))
            out.setdefault("extractor", {"name": pdf.EXTRACTOR, "version": pdf.EXTRACTOR_VERSION})
        elif req["kind"] == "docx":
            from app.modules.knowledge.extract import docx

            out = docx.extract(
                req["path"], max_uncompressed=int(req["max_uncompressed"]), max_members=int(req["max_members"])
            )
            out.setdefault("extractor", {"name": docx.EXTRACTOR, "version": docx.EXTRACTOR_VERSION})
        else:
            out = {"error": {"code": "unsupported_type", "message": "unsupported kind"}}
    except MemoryError:
        out = {"error": {"code": "memory_limit", "message": "Extraction exceeded the memory limit"}}
    except Exception as exc:  # noqa: BLE001 - reported as a structured, content-free error
        out = {"error": {"code": "malformed_document", "message": type(exc).__name__}}
    sys.stdout.write(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
