from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Sequence

from rapidfuzz import fuzz

from app.core.config import Settings, get_settings
from app.models.enums import FindingPolicy, InvoiceStatus, ProcessingStage
from app.services.extraction.types import (
    ExtractedInvoice,
    field_date,
    field_decimal,
    field_str,
)
from app.services.normalization import normalize_reference, to_decimal
from app.services.results import FindingDraft, jsonable, make_finding

STAGE = ProcessingStage.DUPLICATE_DETECTION
NEAR_INVOICE_NUMBER_THRESHOLD = 85.0
FUZZY_DATE_WINDOW_DAYS = 2


@dataclass
class DuplicateDetectionResult:
    findings: list[FindingDraft] = field(default_factory=list)
    exact_duplicate: bool = False
    potential_duplicate: bool = False
    details: dict[str, Any] = field(default_factory=dict)


def _status_value(status: Any) -> str:
    value = getattr(status, "value", status)
    return str(value)


def _run_ids(existing: Any) -> list[int]:
    runs = getattr(existing, "runs", None) or []
    ids = sorted(
        run.id for run in runs if getattr(run, "id", None) is not None
    )
    return ids


def _existing_summary(existing: Any) -> dict[str, Any]:
    run_ids = _run_ids(existing)
    return {
        "invoice_id": existing.id,
        "invoice_number": existing.invoice_number,
        "status": _status_value(existing.status),
        "vendor_id": existing.vendor_id,
        "total_amount": existing.total_amount,
        "invoice_date": existing.invoice_date,
        "previous_run_id": run_ids[-1] if run_ids else None,
        "previous_run_ids": run_ids,
    }


def detect_duplicates(
    invoice: ExtractedInvoice,
    *,
    content_sha256: str,
    vendor_id: int | None,
    existing_invoices: Sequence[Any],
    current_invoice_id: int | None = None,
    settings: Settings | None = None,
) -> DuplicateDetectionResult:
    settings = settings or get_settings()
    findings: list[FindingDraft] = []

    raw_number = (field_str(invoice.invoice_number) or "").strip() or None
    normalized_number = normalize_reference(raw_number)
    invoice_total = field_decimal(invoice.total_amount)
    invoice_date = field_date(invoice.invoice_date)
    total_amount = invoice_total if invoice_total is not None else None

    details: dict[str, Any] = {
        "input": {
            "vendor_id": vendor_id,
            "invoice_number": raw_number,
            "normalized_invoice_number": normalized_number or None,
            "content_sha256": content_sha256,
            "total_amount": total_amount,
            "invoice_date": invoice_date,
        },
        "exact_duplicate": False,
        "potential_duplicate": False,
        "exact_matches": [],
        "fuzzy_matches": [],
    }

    def add(
        code: str,
        policy: FindingPolicy,
        message: str,
        *,
        field_name: str | None = None,
        finding_details: dict[str, Any] | None = None,
    ) -> None:
        findings.append(
            make_finding(
                STAGE,
                code,
                policy,
                message,
                field=field_name,
                details=finding_details,
            )
        )

    candidates: list[Any] = []
    for existing in existing_invoices:
        if current_invoice_id is not None and getattr(existing, "id", None) == current_invoice_id:
            continue
        if _status_value(getattr(existing, "status", None)) == InvoiceStatus.FAILED.value:
            continue
        candidates.append(existing)

    exact_matches: list[dict[str, Any]] = []

    if content_sha256:
        sha_matches = [
            existing
            for existing in candidates
            if getattr(existing, "content_sha256", None) == content_sha256
        ]
        if sha_matches:
            summaries = [_existing_summary(existing) for existing in sha_matches]
            exact_matches.append({"match_type": "file_sha256", "existing_invoices": summaries})
            add(
                "DUPLICATE_FILE",
                FindingPolicy.HARD_REJECT,
                "This exact PDF file has already been submitted to LedgerFlow.",
                field_name="file",
                finding_details={
                    "content_sha256": content_sha256,
                    "existing_invoices": summaries,
                },
            )

    if normalized_number and vendor_id is not None:
        number_matches = []
        for existing in candidates:
            existing_number = normalize_reference(
                getattr(existing, "normalized_invoice_number", None)
                or getattr(existing, "invoice_number", None)
            )
            if getattr(existing, "vendor_id", None) == vendor_id and existing_number == normalized_number:
                number_matches.append(existing)
        if number_matches:
            summaries = [_existing_summary(existing) for existing in number_matches]
            exact_matches.append(
                {
                    "match_type": "vendor_invoice_number",
                    "normalized_invoice_number": normalized_number,
                    "existing_invoices": summaries,
                }
            )
            add(
                "DUPLICATE_INVOICE_NUMBER",
                FindingPolicy.HARD_REJECT,
                f"Invoice number {raw_number} has already been submitted by this vendor.",
                field_name="invoice_number",
                finding_details={
                    "vendor_id": vendor_id,
                    "invoice_number": raw_number,
                    "normalized_invoice_number": normalized_number,
                    "existing_invoices": summaries,
                },
            )

    exact_duplicate = bool(exact_matches)
    details["exact_duplicate"] = exact_duplicate
    details["exact_matches"] = exact_matches

    if exact_duplicate:
        details["findings_count"] = len(findings)
        return DuplicateDetectionResult(
            findings=findings,
            exact_duplicate=True,
            potential_duplicate=False,
            details=jsonable(details),
        )

    fuzzy_matches: list[dict[str, Any]] = []
    if vendor_id is not None and invoice_total is not None:
        tolerance = settings.rounding_tolerance
        for existing in candidates:
            if getattr(existing, "vendor_id", None) != vendor_id:
                continue
            existing_total = to_decimal(getattr(existing, "total_amount", None))
            if existing_total is None:
                continue
            total_difference = abs(invoice_total - existing_total)
            if total_difference > tolerance:
                continue

            existing_date = getattr(existing, "invoice_date", None)
            date_difference_days: int | None = None
            if isinstance(invoice_date, date) and isinstance(existing_date, date):
                date_difference_days = abs((invoice_date - existing_date).days)
            date_close = (
                invoice_date is None
                or existing_date is None
                or (
                    date_difference_days is not None
                    and date_difference_days <= FUZZY_DATE_WINDOW_DAYS
                )
            )
            reasons: list[str] = []
            if date_close:
                reasons.append("same_vendor_same_amount_close_date")

            existing_number = normalize_reference(
                getattr(existing, "normalized_invoice_number", None)
                or getattr(existing, "invoice_number", None)
            )
            number_similarity: float | None = None
            if normalized_number and existing_number:
                number_similarity = float(fuzz.ratio(normalized_number, existing_number))
                if number_similarity >= NEAR_INVOICE_NUMBER_THRESHOLD:
                    reasons.append("same_vendor_same_amount_similar_invoice_number")

            if not reasons:
                continue

            summary = _existing_summary(existing)
            summary.update(
                {
                    "reasons": reasons,
                    "total_difference": total_difference,
                    "date_difference_days": date_difference_days,
                    "invoice_number_similarity": (
                        round(number_similarity, 2)
                        if number_similarity is not None
                        else None
                    ),
                }
            )
            fuzzy_matches.append(summary)

    details["fuzzy_matches"] = fuzzy_matches
    if fuzzy_matches:
        details["potential_duplicate"] = True
        add(
            "POTENTIAL_DUPLICATE",
            FindingPolicy.REVIEW_OVERRIDEABLE,
            "A previously submitted invoice from this vendor has the same amount and close identifying information; verify whether this is a duplicate.",
            field_name="invoice_number",
            finding_details={
                "vendor_id": vendor_id,
                "invoice_number": raw_number,
                "total_amount": total_amount,
                "invoice_date": invoice_date,
                "candidates": fuzzy_matches,
            },
        )

    details["findings_count"] = len(findings)
    return DuplicateDetectionResult(
        findings=findings,
        exact_duplicate=False,
        potential_duplicate=bool(fuzzy_matches),
        details=jsonable(details),
    )
