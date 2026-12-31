from __future__ import annotations

from typing import Any


class AppError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        details: Any | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


class NotFoundError(AppError):
    def __init__(self, code: str, message: str, *, details: Any | None = None) -> None:
        super().__init__(code, message, status_code=404, details=details)


class ConflictError(AppError):
    def __init__(self, code: str, message: str, *, details: Any | None = None) -> None:
        super().__init__(code, message, status_code=409, details=details)


class BadRequestError(AppError):
    def __init__(self, code: str, message: str, *, details: Any | None = None) -> None:
        super().__init__(code, message, status_code=400, details=details)


class ForbiddenError(AppError):
    def __init__(self, code: str, message: str, *, details: Any | None = None) -> None:
        super().__init__(code, message, status_code=403, details=details)


class ValidationAppError(AppError):
    def __init__(self, code: str, message: str, *, details: Any | None = None) -> None:
        super().__init__(code, message, status_code=422, details=details)


class UnsupportedMediaTypeError(AppError):
    def __init__(self, code: str, message: str, *, details: Any | None = None) -> None:
        super().__init__(code, message, status_code=415, details=details)


class PayloadTooLargeError(AppError):
    def __init__(self, code: str, message: str, *, details: Any | None = None) -> None:
        super().__init__(code, message, status_code=413, details=details)


class ExtractionError(AppError):
    """Raised when a document cannot be turned into usable invoice data."""

    def __init__(self, code: str, message: str, *, details: Any | None = None) -> None:
        super().__init__(code, message, status_code=422, details=details)
