from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Mapping, Sequence

from app.core.config import Settings, get_settings
from app.models.enums import FindingPolicy, ProcessingStage, PurchaseOrderStatus
from app.models.purchase_order import PurchaseOrder
from app.models.vendor import Vendor
from app.services.extraction.types import ExtractedInvoice, field_decimal, field_str
from app.services.normalization import normalize_currency, normalize_reference
from app.services.results import FindingDraft, jsonable, make_finding

STAGE = ProcessingStage.PO_MATCHING


@dataclass
class POMatchingResult:
    purchase_order: PurchaseOrder | None
    matched: bool
    method: str
    findings: list[FindingDraft] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


def _po_summary(po: PurchaseOrder, consumed: Decimal) -> dict[str, Any]:
    remaining = Decimal(po.total_amount) - consumed
    return {
        "purchase_order_id": po.id,
        "po_number": po.po_number,
        "vendor_id": po.vendor_id,
        "status": po.status,
        "currency": po.currency,
        "total_amount": po.total_amount,
        "consumed_amount": consumed,
        "remaining_amount": remaining,
    }


def _candidate_entry(po: PurchaseOrder, consumed: Decimal) -> dict[str, Any]:
    summary = _po_summary(po, consumed)
    summary["eligible"] = None
    summary["ineligible_reasons"] = []
    return summary


def match_purchase_order(
    invoice: ExtractedInvoice,
    vendor: Vendor | None,
    purchase_orders: Sequence[PurchaseOrder],
    consumed_by_po: Mapping[int, Decimal] | None = None,
    settings: Settings | None = None,
) -> POMatchingResult:
    settings = settings or get_settings()
    consumed_map: Mapping[int, Decimal] = consumed_by_po or {}

    raw_po_number = (field_str(invoice.po_number) or "").strip() or None
    normalized_po_number = normalize_reference(raw_po_number)
    invoice_total = field_decimal(invoice.total_amount)
    invoice_currency = normalize_currency(field_str(invoice.currency))

    findings: list[FindingDraft] = []
    details: dict[str, Any] = {
        "input": {
            "po_number": raw_po_number,
            "normalized_po_number": normalized_po_number or None,
            "invoice_total": invoice_total,
            "invoice_currency": invoice_currency,
        },
        "method": "none",
        "matched": False,
        "purchase_order": None,
        "candidates": [],
        "reason": None,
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

    def consumed_for(po: PurchaseOrder) -> Decimal:
        return Decimal(consumed_map.get(po.id, Decimal("0")))

    def finish(
        po: PurchaseOrder | None,
        *,
        matched: bool,
        method: str,
        reason: str | None = None,
        extra_details: dict[str, Any] | None = None,
    ) -> POMatchingResult:
        details["method"] = method
        details["matched"] = matched
        details["reason"] = reason
        details["purchase_order"] = (
            _po_summary(po, consumed_for(po)) if po is not None else None
        )
        if extra_details:
            details.update(extra_details)
        details["findings_count"] = len(findings)
        return POMatchingResult(
            purchase_order=po,
            matched=matched,
            method=method,
            findings=findings,
            details=jsonable(details),
        )

    if raw_po_number is not None and not normalized_po_number:
        add(
            "PO_REFERENCE_INVALID",
            FindingPolicy.REVIEW_BLOCKING,
            "The printed purchase order reference could not be normalized into a usable PO number.",
            field_name="po_number",
            finding_details={"po_number": raw_po_number},
        )
        return finish(None, matched=False, method="none", reason="invalid_po_reference")

    if normalized_po_number:
        matches = [
            po
            for po in purchase_orders
            if normalize_reference(po.po_number) == normalized_po_number
            or po.normalized_po_number == normalized_po_number
        ]
        if not matches:
            add(
                "PO_NOT_FOUND",
                FindingPolicy.HARD_REJECT,
                f"No purchase order matches reference {raw_po_number}.",
                field_name="po_number",
                finding_details={"po_number": raw_po_number, "normalized_po_number": normalized_po_number},
            )
            return finish(None, matched=False, method="explicit", reason="po_not_found")

        po = matches[0]
        consumed = consumed_for(po)
        po_summary = _po_summary(po, consumed)
        usable = True

        if po.status != PurchaseOrderStatus.APPROVED:
            usable = False
            add(
                "PO_NOT_APPROVED",
                FindingPolicy.HARD_REJECT,
                f"Purchase order {po.po_number} has status {po.status.value} and cannot be invoiced.",
                field_name="po_number",
                finding_details=po_summary,
            )

        if vendor is None:
            usable = False
            add(
                "PO_VENDOR_UNVERIFIED",
                FindingPolicy.REVIEW_BLOCKING,
                f"Purchase order {po.po_number} was found, but the vendor could not be reliably identified to verify the PO association.",
                field_name="po_number",
                finding_details={"candidate_purchase_order": po_summary},
            )
        elif po.vendor_id != vendor.id:
            usable = False
            add(
                "PO_VENDOR_MISMATCH",
                FindingPolicy.HARD_REJECT,
                f"Purchase order {po.po_number} belongs to a different vendor than the identified invoice vendor.",
                field_name="po_number",
                finding_details={
                    "purchase_order": po_summary,
                    "invoice_vendor": {"vendor_id": vendor.id, "vendor_name": vendor.name},
                },
            )

        if invoice_currency is None:
            usable = False
            add(
                "PO_CURRENCY_UNVERIFIED",
                FindingPolicy.REVIEW_BLOCKING,
                "The invoice currency is missing, so consistency with the purchase order currency could not be verified.",
                field_name="currency",
                finding_details={"po_currency": po.currency, "invoice_currency": None},
            )
        elif normalize_currency(po.currency) != invoice_currency:
            usable = False
            add(
                "PO_CURRENCY_MISMATCH",
                FindingPolicy.HARD_REJECT,
                f"Invoice currency {invoice_currency} does not match the purchase order currency {po.currency}.",
                field_name="currency",
                finding_details={
                    "po_currency": po.currency,
                    "invoice_currency": invoice_currency,
                },
            )

        reason = None if usable else "explicit_po_failed_validation"
        return finish(po, matched=usable, method="explicit", reason=reason)

    if vendor is None:
        add(
            "PO_NOT_IDENTIFIED",
            FindingPolicy.REVIEW_BLOCKING,
            "No purchase order reference was provided, and a PO cannot be inferred because the vendor was not reliably identified.",
            field_name="po_number",
            finding_details={"reason": "vendor_unverified"},
        )
        return finish(None, matched=False, method="none", reason="vendor_unverified")

    if invoice_total is None or invoice_total <= 0:
        add(
            "PO_NOT_IDENTIFIED",
            FindingPolicy.REVIEW_BLOCKING,
            "No purchase order reference was provided, and a PO cannot be inferred without a valid invoice total.",
            field_name="po_number",
            finding_details={"reason": "missing_invoice_total", "invoice_total": invoice_total},
        )
        return finish(None, matched=False, method="none", reason="missing_invoice_total")

    if invoice_currency is None:
        add(
            "PO_NOT_IDENTIFIED",
            FindingPolicy.REVIEW_BLOCKING,
            "No purchase order reference was provided, and a PO cannot be inferred without an invoice currency.",
            field_name="po_number",
            finding_details={"reason": "missing_currency"},
        )
        return finish(None, matched=False, method="none", reason="missing_currency")

    candidates: list[dict[str, Any]] = []
    eligible: list[tuple[PurchaseOrder, Decimal]] = []
    for po in purchase_orders:
        if po.vendor_id != vendor.id:
            continue
        consumed = consumed_for(po)
        entry = _candidate_entry(po, consumed)
        reasons: list[str] = []
        if po.status != PurchaseOrderStatus.APPROVED:
            reasons.append("po_not_approved")
        if normalize_currency(po.currency) != invoice_currency:
            reasons.append("currency_mismatch")
        remaining = Decimal(po.total_amount) - consumed
        if remaining < invoice_total:
            reasons.append("insufficient_remaining_balance")
        entry["eligible"] = not reasons
        entry["ineligible_reasons"] = reasons
        candidates.append(entry)
        if not reasons:
            eligible.append((po, consumed))

    details["candidates"] = candidates

    if len(eligible) == 1:
        po, _consumed = eligible[0]
        add(
            "PO_INFERRED",
            FindingPolicy.INFO,
            f"No PO reference was provided; matched the only eligible approved PO {po.po_number} for this vendor.",
            field_name="po_number",
            finding_details={
                "purchase_order_id": po.id,
                "po_number": po.po_number,
                "invoice_total": invoice_total,
                "remaining_amount": Decimal(po.total_amount) - consumed_for(po),
            },
        )
        return finish(po, matched=True, method="inferred", reason="unique_eligible_po")

    if len(eligible) > 1:
        eligible_ids = {po.id for po, _ in eligible}
        add(
            "PO_AMBIGUOUS",
            FindingPolicy.REVIEW_BLOCKING,
            "No PO reference was provided and multiple eligible purchase orders could match this invoice; manual review is required.",
            field_name="po_number",
            finding_details={
                "candidates": [c for c in candidates if c["purchase_order_id"] in eligible_ids]
            },
        )
        return finish(None, matched=False, method="none", reason="multiple_eligible_pos")

    add(
        "PO_NOT_IDENTIFIED",
        FindingPolicy.REVIEW_BLOCKING,
        "No PO reference was provided and no eligible approved purchase order could be identified for this vendor, currency, and invoice amount.",
        field_name="po_number",
        finding_details={
            "reason": "no_eligible_po",
            "invoice_total": invoice_total,
            "invoice_currency": invoice_currency,
            "candidates": candidates,
        },
    )
    return finish(None, matched=False, method="none", reason="no_eligible_po")
