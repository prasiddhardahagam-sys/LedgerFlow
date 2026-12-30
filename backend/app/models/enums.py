from __future__ import annotations

from enum import StrEnum

from sqlalchemy import Enum as SAEnum


def str_enum(enum_cls: type[StrEnum], name: str) -> SAEnum:
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=False,
        length=40,
        create_constraint=True,
        validate_strings=True,
        values_callable=lambda cls: [member.value for member in cls],
    )


class VendorStatus(StrEnum):
    APPROVED = "APPROVED"
    PENDING = "PENDING"
    SUSPENDED = "SUSPENDED"
    INACTIVE = "INACTIVE"


class PurchaseOrderStatus(StrEnum):
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    CLOSED = "CLOSED"
    CANCELLED = "CANCELLED"


class InvoiceStatus(StrEnum):
    UPLOADED = "UPLOADED"
    PROCESSING = "PROCESSING"
    APPROVED = "APPROVED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class RunStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class Decision(StrEnum):
    APPROVED = "APPROVED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    REJECTED = "REJECTED"


class ExtractionSource(StrEnum):
    TEXT = "text"
    OCR = "ocr"
    LLM = "llm"
    MANUAL = "manual"
    NONE = "none"


class FindingSeverity(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class FindingPolicy(StrEnum):
    INFO = "INFO"
    REVIEW_OVERRIDEABLE = "REVIEW_OVERRIDEABLE"
    REVIEW_BLOCKING = "REVIEW_BLOCKING"
    HARD_REJECT = "HARD_REJECT"


class ConsumptionSource(StrEnum):
    AUTO = "AUTO"
    MANUAL = "MANUAL"


class RunTrigger(StrEnum):
    AUTO = "AUTO"
    RETRY = "RETRY"


class ProcessingStage(StrEnum):
    UPLOAD = "upload"
    EXTRACTION = "extraction"
    VALIDATION = "validation"
    VENDOR_VERIFICATION = "vendor_verification"
    PO_MATCHING = "po_matching"
    DUPLICATE_DETECTION = "duplicate_detection"
    RECONCILIATION = "reconciliation"
    DECISION = "decision"


STAGE_ORDER: list[ProcessingStage] = [
    ProcessingStage.UPLOAD,
    ProcessingStage.EXTRACTION,
    ProcessingStage.VALIDATION,
    ProcessingStage.VENDOR_VERIFICATION,
    ProcessingStage.PO_MATCHING,
    ProcessingStage.DUPLICATE_DETECTION,
    ProcessingStage.RECONCILIATION,
    ProcessingStage.DECISION,
]
