from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import PurePosixPath

from app.core.config import Settings
from app.core.exceptions import (
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
    ValidationAppError,
)

ALLOWED_PDF_CONTENT_TYPES = {
    "application/pdf",
    "application/x-pdf",
    "application/octet-stream",
}


@dataclass(frozen=True)
class ValidatedPdfUpload:
    filename: str
    content: bytes
    size_bytes: int
    sha256: str
    content_type: str = "application/pdf"


def _safe_filename(raw: str) -> str:
    normalized = raw.replace("\\", "/").strip()
    name = PurePosixPath(normalized).name.strip() if normalized else ""
    if not name:
        raise ValidationAppError("INVALID_FILENAME", "The uploaded file must have a filename.")
    if len(name) > 255:
        raise ValidationAppError("FILENAME_TOO_LONG", "The filename exceeds the 255 character limit.")
    if not name.lower().endswith(".pdf"):
        raise UnsupportedMediaTypeError(
            "UNSUPPORTED_FILE_TYPE",
            "Only PDF invoice files are accepted.",
            details={"filename": name},
        )
    return name


def validate_pdf_upload(
    *,
    filename: str | None,
    content_type: str | None,
    content: bytes,
    settings: Settings,
) -> ValidatedPdfUpload:
    safe_name = _safe_filename(filename or "")
    mime = (content_type or "application/octet-stream").split(";", 1)[0].strip().lower()
    if mime not in ALLOWED_PDF_CONTENT_TYPES:
        raise UnsupportedMediaTypeError(
            "UNSUPPORTED_MEDIA_TYPE",
            "Only PDF invoice files are accepted.",
            details={"content_type": mime},
        )
    if len(content) > settings.max_upload_bytes:
        raise PayloadTooLargeError(
            "FILE_TOO_LARGE",
            f"The uploaded file exceeds the {settings.max_upload_mb} MB limit.",
            details={"max_bytes": settings.max_upload_bytes, "size_bytes": len(content)},
        )
    if not content:
        raise ValidationAppError("EMPTY_FILE", "The uploaded file is empty.")
    if not content.lstrip().startswith(b"%PDF-"):
        raise ValidationAppError(
            "INVALID_PDF",
            "The uploaded file is not a valid PDF document.",
        )
    return ValidatedPdfUpload(
        filename=safe_name,
        content=content,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
    )
