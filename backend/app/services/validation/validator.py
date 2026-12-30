from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from app.core.config import Settings, get_settings
from app.models.enums import ExtractionSource, FindingPolicy, ProcessingStage
from app.services.extraction.types import (
    ExtractedInvoice,
    FieldValue,
    field_date,
    field_decimal,
    field_str,
)
from app.services.normalization import normalize_currency, normalize_reference
from app.services.results import FindingDraft, jsonable, make_finding

STAGE = ProcessingStage.VALIDATION
INVOICE_NUMBER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _\-/.#]*$")

REQUIRED_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("invoice_number", "MISSING_INVOICE_NUMBER", "Invoice number is missing."),
    ("invoice_date", "MISSING_INVOICE_DATE", "Invoice date is missing."),
    ("currency", "MISSING_CURRENCY", "Invoice currency is missing."),
    ("subtotal", "MISSING_SUBTOTAL", "Invoice subtotal is missing."),
    ("tax_amount", "MISSING_TAX_AMOUNT", "Invoice tax amount is missing."),
    ("total_amount", "MISSING_TOTAL_AMOUNT", "Invoice total amount is missing."),
    ("line_items", "MISSING_LINE_ITEMS", "No invoice line items were extracted."),
)

CONFIDENCE_FIELD_LABELS: tuple[tuple[str, str], ...] = (
    ("vendor_name", "vendor name"),
    ("vendor_tax_id", "vendor tax ID"),
    ("invoice_number", "invoice number"),
    ("invoice_date", "invoice date"),
    ("due_date", "due date"),
    ("po_number", "purchase order number"),
    ("currency", "currency"),
    ("subtotal", "subtotal"),
    ("tax_amount", "tax amount"),
    ("total_amount", "total amount"),
)


@dataclass
class ValidationResult:
    findings: list[FindingDraft] = field(default_factory=list)
    arithmetic: dict[str, Any] = field(default_factory=dict)

    def policy_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for finding in self.findings:
            counts[finding.policy.value] = counts.get(finding.policy.value, 0) + 1
        return counts


def _field_value(invoice: ExtractedInvoice, name: str) -> Any:
    attr = getattr(invoice, name, None)
    if isinstance(attr, FieldValue):
        return attr.value
    return attr


def _money_str(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def validate_invoice(
    invoice: ExtractedInvoice,
    settings: Settings | None = None,
    *,
    as_of: date | None = None,
) -> ValidationResult:
    settings = settings or get_settings()
    today = as_of or date.today()
    findings: list[FindingDraft] = []
    arithmetic: dict[str, Any] = {}

    def add(code: str, policy: FindingPolicy, message: str, *, field: str | None = None, details: dict[str, Any] | None = None) -> None:
        findings.append(
            make_finding(STAGE, code, policy, message, field=field, details=details)
        )

    vendor_identified = bool(field_str(invoice.vendor_name)) or bool(field_str(invoice.vendor_tax_id))
    if not vendor_identified:
        add(
            "MISSING_VENDOR_IDENTITY",
            FindingPolicy.REVIEW_BLOCKING,
            "Neither a vendor name nor a vendor tax ID was extracted.",
            field="vendor_name",
        )

    for field_name, code, message in REQUIRED_FIELDS:
        value = _field_value(invoice, field_name)
        is_missing = value is None or value == "" or value == []
        if is_missing:
            add(code, FindingPolicy.REVIEW_BLOCKING, message, field=field_name)

    invoice_number_raw = field_str(invoice.invoice_number)
    if invoice_number_raw is not None:
        stripped = invoice_number_raw.strip()
        normalized = normalize_reference(stripped)
        if (
            len(normalized) < 2
            or len(stripped) > 120
            or not INVOICE_NUMBER_RE.match(stripped)
        ):
            add(
                "INVALID_INVOICE_NUMBER",
                FindingPolicy.REVIEW_BLOCKING,
                "The invoice number is not in a usable format.",
                field="invoice_number",
                details={"invoice_number": stripped},
            )

    invoice_date = field_date(invoice.invoice_date)
    if invoice_date is not None:
        if invoice_date < date(2000, 1, 1) or invoice_date > today + timedelta(days=1):
            add(
                "INVOICE_DATE_OUT_OF_RANGE",
                FindingPolicy.REVIEW_BLOCKING,
                "The invoice date is outside the accepted processing range.",
                field="invoice_date",
                details={"invoice_date": invoice_date, "as_of": today},
            )
    due_date = field_date(invoice.due_date)
    if due_date is not None and invoice_date is not None and due_date < invoice_date:
        add(
            "DUE_DATE_BEFORE_INVOICE_DATE",
            FindingPolicy.REVIEW_BLOCKING,
            "The due date is earlier than the invoice date.",
            field="due_date",
            details={"invoice_date": invoice_date, "due_date": due_date},
        )

    currency = normalize_currency(field_str(invoice.currency))
    if currency is not None and currency not in settings.supported_currency_set:
        add(
            "UNSUPPORTED_CURRENCY",
            FindingPolicy.REVIEW_BLOCKING,
            f"Currency {currency} is not supported by this deployment.",
            field="currency",
            details={"currency": currency, "supported": sorted(settings.supported_currency_set)},
        )

    subtotal = field_decimal(invoice.subtotal)
    tax_amount = field_decimal(invoice.tax_amount)
    total_amount = field_decimal(invoice.total_amount)

    for field_name, value in (
        ("subtotal", subtotal),
        ("tax_amount", tax_amount),
        ("total_amount", total_amount),
    ):
        if value is None:
            if _field_value(invoice, field_name) not in (None, ""):
                add(
                    "INVALID_AMOUNT",
                    FindingPolicy.REVIEW_BLOCKING,
                    f"The {field_name.replace('_', ' ')} is not a valid decimal amount.",
                    field=field_name,
                )
            continue
        if value < 0:
            add(
                "NEGATIVE_AMOUNT",
                FindingPolicy.REVIEW_BLOCKING,
                f"The {field_name.replace('_', ' ')} cannot be negative.",
                field=field_name,
                details={field_name: value},
            )

    if total_amount is not None and total_amount <= 0:
        add(
            "NON_POSITIVE_TOTAL",
            FindingPolicy.REVIEW_BLOCKING,
            "The invoice total must be greater than zero.",
            field="total_amount",
            details={"total_amount": total_amount},
        )

    tolerance = settings.rounding_tolerance

    if subtotal is not None and tax_amount is not None and total_amount is not None:
        expected_total = subtotal + tax_amount
        difference = abs(total_amount - expected_total)
        arithmetic["subtotal_plus_tax"] = {
            "subtotal": subtotal,
            "tax_amount": tax_amount,
            "expected_total": expected_total,
            "stated_total": total_amount,
            "difference": difference,
            "tolerance": tolerance,
        }
        if difference > tolerance:
            add(
                "INVOICE_TOTAL_MISMATCH",
                FindingPolicy.REVIEW_BLOCKING,
                "Subtotal plus tax does not equal the stated invoice total.",
                field="total_amount",
                details={
                    "subtotal": subtotal,
                    "tax_amount": tax_amount,
                    "expected_total": expected_total,
                    "stated_total": total_amount,
                    "difference": difference,
                    "tolerance": tolerance,
                },
            )

    items = invoice.line_items
    if items:
        parse_invalid_rows = False
        line_sum = Decimal("0")
        all_totals_present = True
        for index, item in enumerate(items, start=1):
            row_issues: list[str] = []
            if not item.description or not item.description.strip():
                row_issues.append("description")
            if item.quantity is None:
                row_issues.append("quantity")
            if item.unit_price is None:
                row_issues.append("unit_price")
            if item.total is None:
                row_issues.append("total")
            if row_issues:
                parse_invalid_rows = True
                add(
                    "LINE_ITEM_INCOMPLETE",
                    FindingPolicy.REVIEW_BLOCKING,
                    f"Line item {index} is missing required values.",
                    field="line_items",
                    details={"line_number": index, "missing": row_issues},
                )

            if item.quantity is not None and item.quantity <= 0:
                add(
                    "INVALID_LINE_QUANTITY",
                    FindingPolicy.REVIEW_BLOCKING,
                    f"Line item {index} has a non-positive quantity.",
                    field="line_items",
                    details={"line_number": index, "quantity": item.quantity},
                )
            if item.unit_price is not None and item.unit_price < 0:
                add(
                    "INVALID_LINE_UNIT_PRICE",
                    FindingPolicy.REVIEW_BLOCKING,
                    f"Line item {index} has a negative unit price.",
                    field="line_items",
                    details={"line_number": index, "unit_price": item.unit_price},
                )
            if item.total is not None and item.total < 0:
                add(
                    "NEGATIVE_LINE_TOTAL",
                    FindingPolicy.REVIEW_BLOCKING,
                    f"Line item {index} has a negative line total.",
                    field="line_items",
                    details={"line_number": index, "total": item.total},
                )

            if item.total is None:
                all_totals_present = False
            else:
                line_sum += item.total

            if item.quantity is not None and item.unit_price is not None and item.total is not None:
                expected_line_total = item.quantity * item.unit_price
                line_difference = abs(item.total - expected_line_total)
                if line_difference > tolerance:
                    add(
                        "LINE_TOTAL_MISMATCH",
                        FindingPolicy.REVIEW_BLOCKING,
                        f"Line item {index} quantity times unit price does not match its line total.",
                        field="line_items",
                        details={
                            "line_number": index,
                            "description": item.description,
                            "quantity": item.quantity,
                            "unit_price": item.unit_price,
                            "expected_total": expected_line_total,
                            "stated_total": item.total,
                            "difference": line_difference,
                            "tolerance": tolerance,
                        },
                    )

        if all_totals_present and subtotal is not None and not parse_invalid_rows:
            subtotal_difference = abs(subtotal - line_sum)
            arithmetic["line_items_sum"] = {
                "line_items_total": line_sum,
                "stated_subtotal": subtotal,
                "difference": subtotal_difference,
                "tolerance": tolerance,
            }
            if subtotal_difference > tolerance:
                add(
                    "SUBTOTAL_LINE_SUM_MISMATCH",
                    FindingPolicy.REVIEW_BLOCKING,
                    "The sum of line item totals does not match the invoice subtotal.",
                    field="subtotal",
                    details={
                        "line_items_total": line_sum,
                        "stated_subtotal": subtotal,
                        "difference": subtotal_difference,
                        "tolerance": tolerance,
                    },
                )

    low_confidence_fields: dict[str, dict[str, Any]] = {}
    for field_name, label in CONFIDENCE_FIELD_LABELS:
        field_value: FieldValue = getattr(invoice, field_name)
        if (
            field_value.value is not None
            and field_value.source != ExtractionSource.MANUAL
            and field_value.confidence is not None
            and field_value.confidence < settings.extraction_min_confidence
        ):
            low_confidence_fields[field_name] = {
                "label": label,
                "confidence": field_value.confidence,
                "source": field_value.source,
            }
    if low_confidence_fields:
        add(
            "LOW_EXTRACTION_CONFIDENCE",
            FindingPolicy.REVIEW_OVERRIDEABLE,
            "One or more extracted fields have confidence below the configured threshold.",
            field=",".join(low_confidence_fields.keys()),
            details={
                "fields": low_confidence_fields,
                "threshold": settings.extraction_min_confidence,
            },
        )
    if (
        invoice.line_items
        and invoice.line_items_confidence is not None
        and invoice.line_items_confidence < settings.extraction_min_confidence
    ):
        add(
            "LOW_LINE_ITEM_CONFIDENCE",
            FindingPolicy.REVIEW_OVERRIDEABLE,
            "Extracted line items have confidence below the configured threshold.",
            field="line_items",
            details={
                "confidence": invoice.line_items_confidence,
                "threshold": settings.extraction_min_confidence,
                "source": invoice.line_items_source,
            },
        )

    arithmetic["tolerance"] = {"rounding": tolerance}
    return ValidationResult(findings=findings, arithmetic=jsonable(arithmetic))
