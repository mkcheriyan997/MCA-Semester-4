"""File-type validation by signature (magic bytes) - never by name or declared type alone."""

from __future__ import annotations

import io
import zipfile
import zlib
from dataclasses import dataclass

PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"
DOCX_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
DOCM_MAIN = "application/vnd.ms-word.document.macroEnabled.main+xml"
MAX_MEMBERS = 2000  # same guard as the DOCX extractor
MAX_CONTENT_TYPES_BYTES = 1_000_000
SUPPORTED = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class UnsupportedFile(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Detected:
    kind: str  # "pdf" | "docx"
    media_type: str


def detect(data: bytes, *, max_bytes: int) -> Detected:
    if len(data) == 0:
        raise UnsupportedFile("empty_file", "The file is empty.")
    if len(data) > max_bytes:
        raise UnsupportedFile("file_too_large", f"The file exceeds the {max_bytes} byte limit.")
    if data.startswith(PDF_MAGIC) or data[:1024].find(PDF_MAGIC) != -1:
        if not data.startswith(PDF_MAGIC):
            raise UnsupportedFile("pdf_prefix_junk", "Data precedes the PDF header; refused.")
        if b"%%EOF" not in data[-2048:]:
            raise UnsupportedFile("pdf_truncated", "The PDF has no end-of-file marker (truncated or malformed).")
        return Detected("pdf", SUPPORTED["pdf"])
    if data.startswith(ZIP_MAGIC):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = set(z.namelist())
                if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                    raise UnsupportedFile("not_docx", "ZIP archive is not a Word (.docx) document.")
                if len(names) > MAX_MEMBERS:
                    raise UnsupportedFile("too_many_members", "The DOCX container has too many parts; refused.")
                info = z.getinfo("[Content_Types].xml")
                if info.file_size > MAX_CONTENT_TYPES_BYTES:
                    raise UnsupportedFile("zip_bomb_suspected", "Oversized DOCX manifest; refused.")
                with z.open(info) as f:  # bounded read: never inflate more than the limit
                    ct = f.read(MAX_CONTENT_TYPES_BYTES).decode("utf-8", "replace")
        except (zipfile.BadZipFile, zlib.error, EOFError, KeyError, NotImplementedError) as exc:
            raise UnsupportedFile("malformed_zip", "Malformed ZIP/DOCX container.") from exc
        if DOCM_MAIN in ct or "vbaProject.bin" in " ".join(names):
            raise UnsupportedFile("macro_enabled", "Macro-enabled Word documents are refused.")
        if DOCX_MAIN not in ct:
            raise UnsupportedFile("not_docx", "ZIP archive is not a Word (.docx) document.")
        return Detected("docx", SUPPORTED["docx"])
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise UnsupportedFile("legacy_ole", "Legacy binary Office files (.doc) are not supported.")
    raise UnsupportedFile("unsupported_type", "Unsupported file type (PDF and DOCX only).")
