from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from app.models.enums import FindingPolicy, FindingSeverity, ProcessingStage


def jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(item) for item in value]
    return value


DEFAULT_SEVERITY = {
    FindingPolicy.INFO: FindingSeverity.INFO,
    FindingPolicy.REVIEW_OVERRIDEABLE: FindingSeverity.WARNING,
    FindingPolicy.REVIEW_BLOCKING: FindingSeverity.ERROR,
    FindingPolicy.HARD_REJECT: FindingSeverity.CRITICAL,
}


@dataclass
class FindingDraft:
    stage: ProcessingStage
    code: str
    policy: FindingPolicy
    message: str
    field: str | None = None
    details: dict[str, Any] | None = None
    severity: FindingSeverity | None = None

    def __post_init__(self) -> None:
        if self.severity is None:
            self.severity = DEFAULT_SEVERITY[self.policy]

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage.value,
            "code": self.code,
            "severity": self.severity.value if self.severity else None,
            "policy": self.policy.value,
            "message": self.message,
            "field": self.field,
            "details": jsonable(self.details) if self.details is not None else None,
        }


def make_finding(
    stage: ProcessingStage,
    code: str,
    policy: FindingPolicy,
    message: str,
    *,
    field: str | None = None,
    details: dict[str, Any] | None = None,
    severity: FindingSeverity | None = None,
) -> FindingDraft:
    return FindingDraft(
        stage=stage,
        code=code,
        policy=policy,
        message=message,
        field=field,
        details=jsonable(details) if details is not None else None,
        severity=severity,
    )
