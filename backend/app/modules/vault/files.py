"""File-type validation and safe naming for uploaded documents."""

from __future__ import annotations

import re
import unicodedata

PDF = "application/pdf"
JPEG = "image/jpeg"
PNG = "image/png"
HEIC = "image/heic"
HEIF = "image/heif"

ALLOWED_CONTENT_TYPES = {PDF: ".pdf", JPEG: ".jpg", PNG: ".png", HEIC: ".heic", HEIF: ".heif"}
_HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}

# Bytes needed to recognise every supported format.
SIGNATURE_BYTES = 32


def sniff(head: bytes) -> str | None:
    """Content type from the file's leading bytes (magic numbers), or None."""
    if head.startswith(b"%PDF-"):
        return PDF
    if head.startswith(b"\xff\xd8\xff"):
        return JPEG
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG
    if len(head) >= 12 and head[4:8] == b"ftyp" and head[8:12] in _HEIF_BRANDS:
        return HEIC if head[8:12] in {b"heic", b"heix", b"hevc", b"hevx"} else HEIF
    return None


def signature_matches(declared: str, head: bytes) -> bool:
    detected = sniff(head)
    if detected is None:
        return False
    if {declared, detected} <= {HEIC, HEIF}:
        return True
    return detected == declared


_UNSAFE = re.compile(r"[^\w .()+-]", re.UNICODE)


def safe_filename(name: str, content_type: str) -> str:
    """A display filename with no path, control characters or misleading extension."""
    name = unicodedata.normalize("NFKC", name).replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C")
    stem = name.rsplit(".", 1)[0] if "." in name else name
    stem = _UNSAFE.sub("_", stem).strip(" ._") or "document"
    stem = re.sub(r"_{2,}", "_", stem)[:80]
    return stem + ALLOWED_CONTENT_TYPES[content_type]


def default_title(filename: str) -> str:
    stem = filename.rsplit(".", 1)[0]
    title = re.sub(r"[_]+", " ", stem).strip() or "Document"
    return title[:120]
