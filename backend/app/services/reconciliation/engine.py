from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from rapidfuzz import fuzz

from app.core.config import Settings, get_settings
from app.models.enums import FindingPolicy, ProcessingStage
from app.services.extraction.types import (
    ExtractedInvoice,
    ExtractedLineItem,
    field_decimal,
)
from app.services.results import FindingDraft, jsonable, make_finding

STAGE = ProcessingStage.RECONCILIATION
LINE_MATCH_THRESHOLD = 82.0


@dataclass
class ReconciliationResult:
    findings: list[FindingDraft] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)
    reconciled: bool = False


def normalize_line_description(value: str | None) -> str:
    if not value:
        return ""
    text = value.casefold().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def _money(value: Decimal | None) -> str:
    return "n/a" if value is None else f"{Decimal(value):,.2f}"


def _pct(value: Decimal | None) -> str:
    return "n/a" if value is None else f"{Decimal(value):.2f}%"


def _line_payload(index: int, item: ExtractedLineItem) -> dict[str, Any]:
    return {
        "invoice_line_number": index,
        "description": item.description,
        "quantity": item.quantity,
        "unit_price": item.unit_price,
        "total": item.total,
    }


def reconcile_invoice(
    invoice: ExtractedInvoice,
    purchase_order: Any | None,
    *,
    consumed_total: Decimal | None = None,
    consumed_item_quantities: Mapping[int, Decimal] | None = None,
    settings: Settings | None = None,
) -> ReconciliationResult:
    settings = settings or get_settings()
    consumed_before = Decimal(consumed_total or Decimal("0"))
    item_quantities = consumed_item_quantities or {}

    if purchase_order is None:
        return ReconciliationResult(
            findings=[],
            details={
                "status": "skipped",
                "reason": "no_usable_purchase_order",
                "findings_count": 0,
            },
            reconciled=False,
        )

    findings: list[FindingDraft] = []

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

    invoice_total = field_decimal(invoice.total_amount)
    invoice_subtotal = field_decimal(invoice.subtotal)
    invoice_tax = field_decimal(invoice.tax_amount)
    po_total = Decimal(purchase_order.total_amount)
    po_subtotal = (
        Decimal(purchase_order.subtotal)
        if getattr(purchase_order, "subtotal", None) is not None
        else None
    )
    po_tax = (
        Decimal(purchase_order.tax_amount)
        if getattr(purchase_order, "tax_amount", None) is not None
        else None
    )
    po_tolerance_pct = Decimal(
        getattr(purchase_order, "tolerance_percentage", None)
        if getattr(purchase_order, "tolerance_percentage", None) is not None
        else settings.default_po_tolerance_pct
    )
    material_pct = Decimal(settings.material_variance_pct)
    tax_tolerance_pp = Decimal(settings.tax_rate_tolerance_pct)

    details: dict[str, Any] = {
        "status": "reconciled",
        "purchase_order": {
            "purchase_order_id": purchase_order.id,
            "po_number": purchase_order.po_number,
            "currency": purchase_order.currency,
            "subtotal": po_subtotal,
            "tax_amount": po_tax,
            "total_amount": po_total,
            "tolerance_percentage": po_tolerance_pct,
            "line_items": [
                {
                    "po_item_id": item.id,
                    "line_number": item.line_number,
                    "description": item.description,
                    "quantity": item.quantity,
                    "unit_price": item.unit_price,
                    "total_amount": item.total_amount,
                }
                for item in (getattr(purchase_order, "items", None) or [])
            ],
        },
        "invoice": {
            "subtotal": invoice_subtotal,
            "tax_amount": invoice_tax,
            "total_amount": invoice_total,
            "currency": invoice.currency.value if hasattr(invoice.currency, "value") else invoice.currency,
        },
        "balance": {},
        "tax": {},
        "line_items": [],
        "unmatched_po_lines": [],
        "quantity_checks": [],
        "findings_count": 0,
    }

    balance_details: dict[str, Any] = {
        "po_total_amount": po_total,
        "consumed_before": consumed_before,
        "remaining_before": po_total - consumed_before,
        "invoice_total": invoice_total,
        "cumulative_after": (
            consumed_before + invoice_total if invoice_total is not None else None
        ),
        "tolerance_percentage": po_tolerance_pct,
        "tolerance_amount": po_total * po_tolerance_pct / Decimal("100"),
    }
    if invoice_total is not None:
        remaining_before = po_total - consumed_before
        cumulative_after = consumed_before + invoice_total
        variance_vs_po_total = invoice_total - po_total
        excess_amount = invoice_total - remaining_before
        excess_percentage = (
            (excess_amount / po_total * Decimal("100")) if po_total > 0 else None
        )
        variance_percentage = (
            (variance_vs_po_total / po_total * Decimal("100")) if po_total > 0 else None
        )
        tolerance_amount = po_total * po_tolerance_pct / Decimal("100")
        balance_details.update(
            {
                "variance_vs_po_total_amount": variance_vs_po_total,
                "variance_vs_po_total_percentage": variance_percentage,
                "excess_amount": excess_amount if excess_amount > 0 else Decimal("0"),
                "excess_percentage": excess_percentage if excess_amount > 0 else Decimal("0"),
            }
        )

        if invoice_total > remaining_before and invoice_total > 0:
            within_tolerance = (
                po_total > 0
                and excess_amount <= tolerance_amount
            )
            band = "within_tolerance" if within_tolerance else "beyond_tolerance"
            balance_details["band"] = band
            finding_details = {
                "po_number": purchase_order.po_number,
                "invoice_total": invoice_total,
                "po_total_amount": po_total,
                "consumed_before": consumed_before,
                "remaining_before": remaining_before,
                "cumulative_after": cumulative_after,
                "excess_amount": excess_amount,
                "excess_percentage": excess_percentage,
                "variance_vs_po_total_amount": variance_vs_po_total,
                "variance_vs_po_total_percentage": variance_percentage,
                "tolerance_percentage": po_tolerance_pct,
                "tolerance_amount": tolerance_amount,
                "band": band,
            }
            if within_tolerance:
                add(
                    "PO_BALANCE_EXCEEDED",
                    FindingPolicy.REVIEW_BLOCKING,
                    (
                        f"Invoice total {_money(invoice_total)} would exceed the remaining balance "
                        f"{_money(remaining_before)} on PO {purchase_order.po_number} by "
                        f"{_money(excess_amount)} ({_pct(excess_percentage)} of the PO total), "
                        f"within the {_pct(po_tolerance_pct)} tolerance. Auto-approval is blocked and "
                        f"manual review is required."
                    ),
                    field_name="total_amount",
                    finding_details=finding_details,
                )
            else:
                add(
                    "PO_BALANCE_EXCEEDED",
                    FindingPolicy.HARD_REJECT,
                    (
                        f"Invoice total {_money(invoice_total)} exceeds the remaining balance "
                        f"{_money(remaining_before)} on PO {purchase_order.po_number} by "
                        f"{_money(excess_amount)} ({_pct(excess_percentage)} of the PO total), "
                        f"beyond the {_pct(po_tolerance_pct)} tolerance."
                    ),
                    field_name="total_amount",
                    finding_details=finding_details,
                )
        else:
            balance_details["band"] = "ok"
    details["balance"] = balance_details

    tax_details: dict[str, Any] = {
        "invoice_subtotal": invoice_subtotal,
        "invoice_tax_amount": invoice_tax,
        "po_subtotal": po_subtotal,
        "po_tax_amount": po_tax,
        "tolerance_percentage_points": tax_tolerance_pp,
        "invoice_tax_rate_percentage": None,
        "po_tax_rate_percentage": None,
        "difference_percentage_points": None,
        "band": "not_evaluated",
    }
    if po_subtotal is None and po_total is not None and po_tax is not None:
        po_subtotal = po_total - po_tax
    if (
        invoice_subtotal is not None
        and invoice_tax is not None
        and po_subtotal is not None
        and po_tax is not None
        and invoice_subtotal > 0
        and po_subtotal > 0
    ):
        invoice_tax_rate = invoice_tax / invoice_subtotal * Decimal("100")
        po_tax_rate = po_tax / po_subtotal * Decimal("100")
        rate_difference = abs(invoice_tax_rate - po_tax_rate)
        tax_details.update(
            {
                "invoice_tax_rate_percentage": invoice_tax_rate,
                "po_tax_rate_percentage": po_tax_rate,
                "difference_percentage_points": rate_difference,
                "band": (
                    "within_tolerance"
                    if rate_difference <= tax_tolerance_pp
                    else "beyond_tolerance"
                ),
            }
        )
        if rate_difference > tax_tolerance_pp:
            add(
                "TAX_RATE_MISMATCH",
                FindingPolicy.REVIEW_BLOCKING,
                (
                    f"Invoice effective tax rate {_pct(invoice_tax_rate)} differs from the "
                    f"PO {purchase_order.po_number} tax rate {_pct(po_tax_rate)} by "
                    f"{_pct(rate_difference)} percentage points, beyond the "
                    f"{_pct(tax_tolerance_pp)} tolerance."
                ),
                field_name="tax_amount",
                finding_details={
                    "invoice_subtotal": invoice_subtotal,
                    "invoice_tax_amount": invoice_tax,
                    "po_subtotal": po_subtotal,
                    "po_tax_amount": po_tax,
                    "invoice_tax_rate_percentage": invoice_tax_rate,
                    "po_tax_rate_percentage": po_tax_rate,
                    "difference_percentage_points": rate_difference,
                    "tolerance_percentage_points": tax_tolerance_pp,
                },
            )
    elif invoice_subtotal == 0 and po_subtotal == 0:
        tax_details.update(
            {
                "invoice_tax_rate_percentage": Decimal("0"),
                "po_tax_rate_percentage": Decimal("0"),
                "difference_percentage_points": Decimal("0"),
                "band": "within_tolerance",
            }
        )
    details["tax"] = tax_details

    po_items = list(getattr(purchase_order, "items", None) or [])
    po_norms = {
        item.id: normalize_line_description(item.description)
        for item in po_items
    }
    line_entries: list[dict[str, Any]] = []
    unmatched_lines: list[dict[str, Any]] = []
    matched_by_po_item: dict[int, list[ExtractedLineItem]] = {item.id: [] for item in po_items}
    matched_po_item_ids: set[int] = set()

    for index, item in enumerate(invoice.line_items, start=1):
        invoice_norm = normalize_line_description(item.description)
        entry = _line_payload(index, item)
        entry.update({"matched": False, "po_item_id": None})
        if not invoice_norm:
            entry["reason"] = "missing_description"
            line_entries.append(entry)
            unmatched_lines.append(entry)
            continue

        best: tuple[tuple[Any, ...], Any, float] | None = None
        for po_item in po_items:
            po_norm = po_norms[po_item.id]
            if not po_norm:
                continue
            score = float(fuzz.token_sort_ratio(invoice_norm, po_norm))
            if score < LINE_MATCH_THRESHOLD:
                continue
            price_penalty = Decimal("0")
            if item.unit_price is not None and po_item.unit_price is not None:
                price_penalty = abs(Decimal(item.unit_price) - Decimal(po_item.unit_price))
            tie_key = (round(score, 4), -price_penalty, -(po_item.line_number or 0))
            if best is None or tie_key > best[0]:
                best = (tie_key, po_item, score)

        if best is None:
            entry["reason"] = "no_matching_po_line"
            line_entries.append(entry)
            unmatched_lines.append(entry)
            continue

        _tie_key, po_item, score = best
        matched_by_po_item[po_item.id].append(item)
        matched_po_item_ids.add(po_item.id)
        entry.update(
            {
                "matched": True,
                "po_item_id": po_item.id,
                "po_line_number": po_item.line_number,
                "po_description": po_item.description,
                "po_quantity": po_item.quantity,
                "po_unit_price": po_item.unit_price,
                "description_similarity": round(score, 2),
            }
        )

        price_check: dict[str, Any] = {
            "invoice_unit_price": item.unit_price,
            "po_unit_price": po_item.unit_price,
            "tolerance_percentage": po_tolerance_pct,
            "material_percentage": material_pct,
            "variance_amount": None,
            "variance_percentage": None,
            "absolute_variance_percentage": None,
            "band": "not_evaluated",
        }
        if item.unit_price is None or po_item.unit_price is None:
            price_check["band"] = "missing_value"
        else:
            invoice_price = Decimal(item.unit_price)
            po_price = Decimal(po_item.unit_price)
            variance_amount = invoice_price - po_price
            price_check["variance_amount"] = variance_amount
            if po_price == 0:
                if invoice_price == 0:
                    price_check.update(
                        {
                            "variance_percentage": Decimal("0"),
                            "absolute_variance_percentage": Decimal("0"),
                            "band": "within_tolerance",
                        }
                    )
                else:
                    price_check["band"] = "material"
                    add(
                        "UNIT_PRICE_VARIANCE",
                        FindingPolicy.HARD_REJECT,
                        (
                            f"Line item {index} ({item.description}) has unit price "
                            f"{_money(invoice_price)} while the PO price is zero."
                        ),
                        field_name="line_items",
                        finding_details={
                            "invoice_line_number": index,
                            "po_item_id": po_item.id,
                            "po_line_number": po_item.line_number,
                            "description": item.description,
                            **price_check,
                        },
                    )
            else:
                variance_pct = variance_amount / po_price * Decimal("100")
                absolute_pct = abs(variance_pct)
                price_check["variance_percentage"] = variance_pct
                price_check["absolute_variance_percentage"] = absolute_pct
                if absolute_pct <= po_tolerance_pct:
                    price_check["band"] = "within_tolerance"
                else:
                    within_material = absolute_pct <= material_pct
                    price_check["band"] = (
                        "within_material_tolerance" if within_material else "material"
                    )
                    finding_details = {
                        "invoice_line_number": index,
                        "po_item_id": po_item.id,
                        "po_line_number": po_item.line_number,
                        "description": item.description,
                        **price_check,
                    }
                    if within_material:
                        add(
                            "UNIT_PRICE_VARIANCE",
                            FindingPolicy.REVIEW_OVERRIDEABLE,
                            (
                                f"Unit price for line item {index} ({item.description}) is "
                                f"{_money(invoice_price)} versus PO price {_money(po_price)} "
                                f"({_pct(variance_pct)}, absolute {_pct(absolute_pct)}), which is within "
                                f"the {_pct(material_pct)} material threshold but outside the "
                                f"{_pct(po_tolerance_pct)} PO tolerance."
                            ),
                            field_name="line_items",
                            finding_details=finding_details,
                        )
                    else:
                        add(
                            "UNIT_PRICE_VARIANCE",
                            FindingPolicy.HARD_REJECT,
                            (
                                f"Unit price for line item {index} ({item.description}) is "
                                f"{_money(invoice_price)} versus PO price {_money(po_price)} "
                                f"({_pct(variance_pct)}, absolute {_pct(absolute_pct)}), exceeding "
                                f"the {_pct(material_pct)} material threshold."
                            ),
                            field_name="line_items",
                            finding_details=finding_details,
                        )
        entry["unit_price_check"] = price_check
        line_entries.append(entry)

    if unmatched_lines:
        add(
            "LINE_ITEM_NOT_ON_PO",
            FindingPolicy.REVIEW_BLOCKING,
            (
                "One or more invoice line items do not match any line on the purchase order."
            ),
            field_name="line_items",
            finding_details={
                "po_number": purchase_order.po_number,
                "lines": [
                    {
                        key: entry.get(key)
                        for key in (
                            "invoice_line_number",
                            "description",
                            "quantity",
                            "unit_price",
                            "total",
                            "reason",
                        )
                    }
                    for entry in unmatched_lines
                ],
            },
        )

    quantity_checks: list[dict[str, Any]] = []
    for po_item in po_items:
        matched_lines = matched_by_po_item.get(po_item.id, [])
        if not matched_lines:
            continue
        check: dict[str, Any] = {
            "po_item_id": po_item.id,
            "po_line_number": po_item.line_number,
            "description": po_item.description,
            "po_quantity": po_item.quantity,
            "consumed_quantity_before": Decimal(item_quantities.get(po_item.id, Decimal("0"))),
            "invoice_quantity": None,
            "remaining_quantity_before": None,
            "cumulative_quantity_after": None,
            "excess_quantity": Decimal("0"),
            "tolerance_quantity": Decimal(po_item.quantity) * po_tolerance_pct / Decimal("100"),
            "tolerance_percentage": po_tolerance_pct,
            "band": "not_evaluated",
        }
        if any(item.quantity is None for item in matched_lines):
            check["band"] = "missing_value"
            quantity_checks.append(check)
            continue

        invoice_quantity = sum((Decimal(item.quantity) for item in matched_lines), Decimal("0"))
        consumed_qty = Decimal(item_quantities.get(po_item.id, Decimal("0")))
        remaining_qty = Decimal(po_item.quantity) - consumed_qty
        tolerance_qty = Decimal(po_item.quantity) * po_tolerance_pct / Decimal("100")
        excess_qty = invoice_quantity - remaining_qty
        check.update(
            {
                "invoice_quantity": invoice_quantity,
                "remaining_quantity_before": remaining_qty,
                "cumulative_quantity_after": consumed_qty + invoice_quantity,
                "excess_quantity": excess_qty if excess_qty > 0 else Decimal("0"),
            }
        )
        if excess_qty > 0:
            within_tolerance = excess_qty <= tolerance_qty
            band = "within_tolerance" if within_tolerance else "beyond_tolerance"
            check["band"] = band
            finding_details = {
                "po_number": purchase_order.po_number,
                "po_item_id": po_item.id,
                "po_line_number": po_item.line_number,
                "description": po_item.description,
                **check,
            }
            if within_tolerance:
                add(
                    "PO_LINE_QUANTITY_EXCEEDED",
                    FindingPolicy.REVIEW_BLOCKING,
                    (
                        f"Invoice quantity {invoice_quantity} for {po_item.description!r} would exceed "
                        f"the remaining PO line quantity {remaining_qty} on PO {purchase_order.po_number} "
                        f"by {excess_qty} (within the {_pct(po_tolerance_pct)} tolerance); "
                        f"auto-approval is blocked and manual review is required."
                    ),
                    field_name="line_items",
                    finding_details=finding_details,
                )
            else:
                add(
                    "PO_LINE_QUANTITY_EXCEEDED",
                    FindingPolicy.HARD_REJECT,
                    (
                        f"Invoice quantity {invoice_quantity} for {po_item.description!r} exceeds "
                        f"the remaining PO line quantity {remaining_qty} on PO {purchase_order.po_number} "
                        f"by {excess_qty}, beyond the {_pct(po_tolerance_pct)} tolerance."
                    ),
                    field_name="line_items",
                    finding_details=finding_details,
                )
        else:
            check["band"] = "ok"
        quantity_checks.append(check)

    details["line_items"] = line_entries
    details["unmatched_po_lines"] = [
        {
            "po_item_id": item.id,
            "line_number": item.line_number,
            "description": item.description,
            "quantity": item.quantity,
            "unit_price": item.unit_price,
            "total_amount": item.total_amount,
        }
        for item in po_items
        if item.id not in matched_po_item_ids
    ]
    details["quantity_checks"] = quantity_checks
    details["findings_count"] = len(findings)

    return ReconciliationResult(
        findings=findings,
        details=jsonable(details),
        reconciled=True,
    )
