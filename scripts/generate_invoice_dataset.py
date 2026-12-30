from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from invoice_dataset_lib import (
    ACCENT_BLUE,
    ACCENT_FOREST,
    ACCENT_PLUM,
    ACCENT_RUST,
    ACCENT_SLATE,
    ACCENT_TEAL,
    AUTO,
    D,
    InvoiceSpec,
    LineItem,
    apply_scan,
    build_error_bytes,
    decimal_text,
    q,
    qty_text,
    render_invoice_pdf,
)

SUNRISE = ("Sunrise Office Supplies Pvt Ltd", "27AABCS1234F1Z5")
HORIZON = ("Horizon Industrial Components Ltd", "27AABCH5678K1Z2")
QUICKFIX = ("QuickFix Traders", "07AAQCF9012L1Z8")
APEX = ("Apex Facility Services LLP", "29AAEFA3456M1Z1")
LEGACY = ("Legacy Print Solutions", "33AABCL7777P1Z9")

TEMPLATE_COLUMNS: dict[str, tuple[str, str, str, str]] = {
    "classic_grid": ("Description", "Qty", "Unit Price", "Amount"),
    "modern_minimal": ("Item", "Qty", "Rate", "Total"),
    "split_blocks": ("Description", "Qty", "Unit Price", "Amount"),
    "dense_retail": ("Item", "Qty", "Rate", "Total"),
    "service_invoice": ("Service", "Units", "Rate", "Amount"),
    "multipage": ("Description", "Qty", "Unit Price", "Amount"),
    "legacy_mono": ("Particulars", "Quantity", "Rate", "Amount"),
    "utility_bill": ("Service", "Units", "Rate", "Amount"),
}

TEMPLATE_PRESETS: dict[str, dict[str, str]] = {
    "classic_grid": {
        "document_title": "TAX INVOICE",
        "vendor_label": "Vendor",
        "tax_id_label": "Vendor Tax ID",
        "invoice_number_label": "Invoice Number",
        "invoice_date_label": "Invoice Date",
        "due_date_label": "Due Date",
        "po_label": "Purchase Order",
        "currency_label": "Currency",
        "subtotal_label": "Subtotal",
        "tax_label": "GST",
        "total_label": "Total",
    },
    "modern_minimal": {
        "document_title": "TAX INVOICE",
        "vendor_label": "Vendor",
        "tax_id_label": "Vendor Tax ID",
        "invoice_number_label": "Invoice Number",
        "invoice_date_label": "Invoice Date",
        "due_date_label": "Due Date",
        "po_label": "Purchase Order",
        "currency_label": "Currency",
        "subtotal_label": "Subtotal",
        "tax_label": "GST",
        "total_label": "Total",
    },
    "split_blocks": {
        "document_title": "INVOICE",
        "vendor_label": "Vendor",
        "tax_id_label": "Vendor Tax ID",
        "invoice_number_label": "Invoice Number",
        "invoice_date_label": "Invoice Date",
        "due_date_label": "Due Date",
        "po_label": "Purchase Order",
        "currency_label": "Currency",
        "subtotal_label": "Subtotal",
        "tax_label": "GST",
        "total_label": "Total",
    },
    "dense_retail": {
        "document_title": "TAX INVOICE",
        "vendor_label": "Seller",
        "tax_id_label": "Tax ID",
        "invoice_number_label": "Invoice No",
        "invoice_date_label": "Invoice Date",
        "due_date_label": "Due Date",
        "po_label": "Purchase Order",
        "currency_label": "Currency",
        "subtotal_label": "Subtotal",
        "tax_label": "GST",
        "total_label": "Total",
    },
    "service_invoice": {
        "document_title": "SERVICE INVOICE",
        "vendor_label": "Supplier",
        "tax_id_label": "GSTIN",
        "invoice_number_label": "Invoice No",
        "invoice_date_label": "Issue Date",
        "due_date_label": "Payment Due",
        "po_label": "PO No",
        "currency_label": "Currency",
        "subtotal_label": "Taxable Value",
        "tax_label": "GST",
        "total_label": "Amount Due",
    },
    "multipage": {
        "document_title": "TAX INVOICE",
        "vendor_label": "Vendor",
        "tax_id_label": "Vendor Tax ID",
        "invoice_number_label": "Invoice Number",
        "invoice_date_label": "Invoice Date",
        "due_date_label": "Due Date",
        "po_label": "Purchase Order",
        "currency_label": "Currency",
        "subtotal_label": "Subtotal",
        "tax_label": "GST",
        "total_label": "Total",
    },
    "legacy_mono": {
        "document_title": "TAX INVOICE",
        "vendor_label": "From",
        "tax_id_label": "Tax ID",
        "invoice_number_label": "Bill No",
        "invoice_date_label": "Bill Date",
        "due_date_label": "Payment Due",
        "po_label": "P.O. Number",
        "currency_label": "Currency",
        "subtotal_label": "Taxable Value",
        "tax_label": "GST",
        "total_label": "Grand Total",
    },
    "utility_bill": {
        "document_title": "TAX BILL",
        "vendor_label": "Supplier",
        "tax_id_label": "GSTIN",
        "invoice_number_label": "Bill No",
        "invoice_date_label": "Bill Date",
        "due_date_label": "Due Date",
        "po_label": "Purchase Order",
        "currency_label": "Currency",
        "subtotal_label": "Taxable Value",
        "tax_label": "Sales Tax",
        "total_label": "Total Amount",
    },
}

TEMPLATE_ACCENTS = {
    "classic_grid": ACCENT_BLUE,
    "modern_minimal": ACCENT_TEAL,
    "split_blocks": ACCENT_BLUE,
    "dense_retail": ACCENT_PLUM,
    "service_invoice": ACCENT_FOREST,
    "multipage": ACCENT_SLATE,
    "legacy_mono": (0.09, 0.10, 0.12),
    "utility_bill": ACCENT_RUST,
}


def L(description: str, quantity: str, unit_price: str, total: str | None = None) -> LineItem:
    return LineItem(
        description=description,
        quantity=D(quantity),
        unit_price=D(unit_price),
        total=None if total is None else D(total),
    )


def invoice_case(
    case_id: str,
    filename: str,
    *,
    template: str,
    pack: str = "regression",
    subdir: str | None = None,
    vendor_name: str | None = SUNRISE[0],
    vendor_tax_id: str | None = SUNRISE[1],
    invoice_number: str | None,
    invoice_date: date | None,
    due_date: date | None = None,
    po_number: str | None = None,
    currency: str | None = "INR",
    items: Sequence[LineItem] = (),
    subtotal: Decimal | None | object = AUTO,
    tax_amount: Decimal | None | object = AUTO,
    total_amount: Decimal | None | object = AUTO,
    tax_rate_pct: Decimal | None = Decimal("18"),
    decision: str = "APPROVED",
    expected_findings: Sequence[str] = (),
    expected_po_number: str | None = None,
    tags: Sequence[str] = (),
    order: int = 0,
    sequence: str | None = None,
    depends_on: Sequence[str] = (),
    requires_clean_db: bool | None = None,
    scan: str | None = None,
    date_format: str = "dmy_text",
    paper: str | None = None,
    accent: tuple[float, float, float] | None = None,
    labels: dict[str, str] | None = None,
    columns: tuple[str, str, str, str] | None = None,
    notes: tuple[str, ...] = ("Please reference this document with your payment.",),
    indian_numbers: bool = False,
    omit_table_header: bool = False,
    force_page_break_after: int | None = None,
    table_desc_width: float | None = None,
    scan_dpi: int = 200,
    scan_angle: float = 0.18,
    scan_noise: float = 0.025,
    scan_contrast: float = 0.94,
) -> InvoiceSpec:
    item_tuple = tuple(items)
    line_sum = q(sum((item.resolved_total() for item in item_tuple), Decimal("0")))
    resolved_subtotal = line_sum if subtotal is AUTO else subtotal
    if tax_amount is AUTO:
        if resolved_subtotal is not None and tax_rate_pct is not None:
            resolved_tax = q(resolved_subtotal * tax_rate_pct / Decimal("100"))
        else:
            resolved_tax = None
    else:
        resolved_tax = tax_amount
    if total_amount is AUTO:
        if resolved_subtotal is not None and resolved_tax is not None:
            resolved_total = q(resolved_subtotal + resolved_tax)
        elif resolved_subtotal is not None:
            resolved_total = resolved_subtotal
        elif resolved_tax is not None:
            resolved_total = resolved_tax
        else:
            resolved_total = None
    else:
        resolved_total = total_amount

    merged_labels = dict(TEMPLATE_PRESETS[template])
    if labels:
        merged_labels.update(labels)
    resolved_columns = columns or TEMPLATE_COLUMNS[template]
    resolved_paper = paper or ("Letter" if template in {"dense_retail", "utility_bill"} else "A4")
    resolved_clean = requires_clean_db
    if resolved_clean is None:
        resolved_clean = not depends_on and not (sequence is not None and order > 1)
    resolved_po = expected_po_number
    if resolved_po is None and decision == "APPROVED" and po_number is not None:
        resolved_po = po_number
    if tax_rate_pct is not None and resolved_tax is None:
        resolved_tax = None

    return InvoiceSpec(
        case_id=case_id,
        filename=filename,
        pack=pack,
        subdir=subdir or pack,
        template=template,
        vendor_name=vendor_name,
        vendor_tax_id=vendor_tax_id,
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        due_date=due_date,
        po_number=po_number,
        currency=currency,
        items=item_tuple,
        subtotal=resolved_subtotal,
        tax_amount=resolved_tax,
        total_amount=resolved_total,
        tax_rate_pct=tax_rate_pct,
        tax_label=merged_labels["tax_label"],
        document_title=merged_labels["document_title"],
        vendor_label=merged_labels["vendor_label"],
        tax_id_label=merged_labels["tax_id_label"],
        invoice_number_label=merged_labels["invoice_number_label"],
        invoice_date_label=merged_labels["invoice_date_label"],
        due_date_label=merged_labels["due_date_label"],
        po_label=merged_labels["po_label"],
        currency_label=merged_labels["currency_label"],
        subtotal_label=merged_labels["subtotal_label"],
        total_label=merged_labels["total_label"],
        columns=resolved_columns,
        date_format=date_format,
        notes=notes,
        paper=resolved_paper,
        accent=accent or TEMPLATE_ACCENTS[template],
        indian_numbers=indian_numbers,
        omit_table_header=omit_table_header,
        force_page_break_after=force_page_break_after,
        table_desc_width=table_desc_width,
        scan=scan,
        scan_dpi=scan_dpi,
        scan_angle=scan_angle,
        scan_noise=scan_noise,
        scan_contrast=scan_contrast,
        decision=decision,
        expected_findings=tuple(expected_findings),
        expected_po_number=resolved_po,
        tags=tuple(tags),
        order=order,
        sequence=sequence,
        depends_on=tuple(depends_on),
        requires_clean_db=resolved_clean,
    )


def error_case(
    case_id: str,
    filename: str,
    *,
    error_kind: str,
    expected_upload_error: str | None = None,
    expected_failure_stage: str | None = None,
    expected_error_code: str | None = None,
    expected_run_status: str,
    tags: Sequence[str] = (),
    expected_findings: Sequence[str] = (),
    order: int = 0,
) -> InvoiceSpec:
    return InvoiceSpec(
        case_id=case_id,
        filename=filename,
        pack="errors",
        subdir="errors",
        template="error_fixture",
        vendor_name=None,
        vendor_tax_id=None,
        invoice_number=None,
        invoice_date=None,
        due_date=None,
        po_number=None,
        currency=None,
        decision=None,
        expected_findings=tuple(expected_findings),
        tags=tuple(tags),
        order=order,
        requires_clean_db=False,
        error_kind=error_kind,
        expected_upload_error=expected_upload_error,
        expected_run_status=expected_run_status,
        expected_failure_stage=expected_failure_stage,
        expected_error_code=expected_error_code,
    )


def copy_case(
    source: InvoiceSpec,
    case_id: str,
    filename: str,
    *,
    decision: str,
    expected_findings: Sequence[str],
    tags: Sequence[str] = (),
    order: int = 0,
    sequence: str | None = None,
    depends_on: Sequence[str] = (),
) -> InvoiceSpec:
    return replace(
        source,
        case_id=case_id,
        filename=filename,
        pack="sequences",
        subdir="sequences/duplicate_pair",
        invoice_number=source.invoice_number,
        expected_po_number=None,
        decision=decision,
        expected_findings=tuple(expected_findings),
        tags=tuple(tags),
        order=order,
        sequence=sequence,
        depends_on=tuple(depends_on),
        requires_clean_db=False,
        source_case_id=source.case_id,
    )


def build_cases() -> list[InvoiceSpec]:
    cases: list[InvoiceSpec] = []

    cases.extend(
        [
            invoice_case(
                "demo_happy_classic",
                "01_happy_classic_tax_invoice.pdf",
                template="classic_grid",
                pack="demo",
                vendor_name=SUNRISE[0],
                vendor_tax_id=SUNRISE[1],
                invoice_number="LFD-DEMO-1001",
                invoice_date=date(2026, 3, 15),
                due_date=date(2026, 4, 14),
                po_number="PO-2026-001",
                items=[
                    L("A4 Copy Paper (80 GSM)", "20", "250"),
                    L("Black Gel Pens (Pack of 10)", "10", "120"),
                ],
                order=1,
                tags=["happy_path", "clean_text", "classic_grid"],
            ),
            invoice_case(
                "demo_happy_modern",
                "02_happy_modern_invoice.pdf",
                template="modern_minimal",
                pack="demo",
                vendor_name=HORIZON[0],
                vendor_tax_id=HORIZON[1],
                invoice_number="LFD-DEMO-1002",
                invoice_date=date(2026, 3, 16),
                due_date=date(2026, 4, 15),
                po_number="PO-2026-002",
                items=[
                    L("Industrial Bearing 6204", "10", "1250"),
                    L("Hydraulic Hose 1/2 inch", "5", "1500"),
                ],
                order=2,
                tags=["happy_path", "clean_text", "modern_minimal"],
            ),
            invoice_case(
                "demo_clean_scan",
                "03_clean_scan_split_invoice.pdf",
                template="split_blocks",
                pack="demo",
                vendor_name=HORIZON[0],
                vendor_tax_id=HORIZON[1],
                invoice_number="LFD-DEMO-1003",
                invoice_date=date(2026, 3, 17),
                due_date=date(2026, 4, 16),
                po_number="PO-2026-002",
                items=[
                    L("Industrial Bearing 6204", "4", "1250"),
                    L("Hydraulic Hose 1/2 inch", "2", "1500"),
                ],
                scan="clean",
                order=3,
                tags=["happy_path", "scanned", "ocr", "split_blocks"],
            ),
            invoice_case(
                "demo_price_variance",
                "04_price_variance_review.pdf",
                template="modern_minimal",
                pack="demo",
                vendor_name=SUNRISE[0],
                vendor_tax_id=SUNRISE[1],
                invoice_number="LFD-DEMO-1004",
                invoice_date=date(2026, 3, 18),
                due_date=date(2026, 4, 17),
                po_number="PO-2026-001",
                items=[L("A4 Copy Paper (80 GSM)", "10", "260")],
                decision="NEEDS_REVIEW",
                expected_findings=["UNIT_PRICE_VARIANCE"],
                order=4,
                tags=["edge_case", "tolerance", "overrideable"],
            ),
            invoice_case(
                "demo_amount_mismatch",
                "05_amount_mismatch_review.pdf",
                template="dense_retail",
                pack="demo",
                vendor_name=SUNRISE[0],
                vendor_tax_id=SUNRISE[1],
                invoice_number="LFD-DEMO-1005",
                invoice_date=date(2026, 3, 19),
                due_date=date(2026, 4, 18),
                po_number="PO-2026-001",
                items=[
                    L("A4 Copy Paper (80 GSM)", "10", "250", "2500"),
                    L("Black Gel Pens (Pack of 10)", "5", "120", "600"),
                ],
                subtotal=D("3200"),
                tax_amount=D("576"),
                total_amount=D("3776"),
                decision="NEEDS_REVIEW",
                expected_findings=["SUBTOTAL_LINE_SUM_MISMATCH"],
                order=5,
                tags=["edge_case", "arithmetic", "dense_retail"],
            ),
            invoice_case(
                "demo_tax_mismatch",
                "06_tax_rate_mismatch_review.pdf",
                template="utility_bill",
                pack="demo",
                vendor_name=HORIZON[0],
                vendor_tax_id=HORIZON[1],
                invoice_number="LFD-DEMO-1006",
                invoice_date=date(2026, 3, 20),
                due_date=date(2026, 4, 19),
                po_number="PO-2026-002",
                items=[L("Industrial Bearing 6204", "2", "1250")],
                subtotal=D("2500"),
                tax_amount=D("900"),
                total_amount=D("3400"),
                tax_rate_pct=D("36"),
                decision="NEEDS_REVIEW",
                expected_findings=["TAX_RATE_MISMATCH"],
                date_format="dmy_slash",
                labels={"tax_label": "Sales Tax", "document_title": "TAX BILL"},
                order=6,
                tags=["edge_case", "tax_mismatch", "utility_bill", "date_dmy_slash"],
            ),
            invoice_case(
                "demo_missing_invoice_number",
                "07_missing_invoice_number.pdf",
                template="modern_minimal",
                pack="demo",
                vendor_name=SUNRISE[0],
                vendor_tax_id=SUNRISE[1],
                invoice_number=None,
                invoice_date=date(2026, 3, 21),
                due_date=date(2026, 4, 20),
                po_number="PO-2026-001",
                items=[
                    L("A4 Copy Paper (80 GSM)", "5", "250"),
                    L("Black Gel Pens (Pack of 10)", "2", "120"),
                ],
                decision="NEEDS_REVIEW",
                expected_findings=["MISSING_INVOICE_NUMBER"],
                order=7,
                tags=["edge_case", "missing_info"],
            ),
            invoice_case(
                "demo_ambiguous_po",
                "08_missing_po_ambiguous.pdf",
                template="split_blocks",
                pack="demo",
                vendor_name=SUNRISE[0],
                vendor_tax_id=SUNRISE[1],
                invoice_number="LFD-DEMO-1008",
                invoice_date=date(2026, 3, 22),
                due_date=date(2026, 4, 21),
                po_number=None,
                items=[L("A4 Copy Paper (80 GSM)", "4", "250")],
                decision="NEEDS_REVIEW",
                expected_findings=["PO_AMBIGUOUS"],
                order=8,
                tags=["edge_case", "missing_info", "po_inference", "split_blocks"],
            ),
            invoice_case(
                "demo_unknown_vendor",
                "09_unknown_vendor.pdf",
                template="modern_minimal",
                pack="demo",
                vendor_name="Northstar Office Interiors",
                vendor_tax_id="27AAACN7788K1Z4",
                invoice_number="LFD-DEMO-1009",
                invoice_date=date(2026, 3, 23),
                due_date=date(2026, 4, 22),
                po_number=None,
                items=[L("Modular Desk Unit", "1", "18000")],
                decision="NEEDS_REVIEW",
                expected_findings=["UNKNOWN_VENDOR", "PO_NOT_IDENTIFIED"],
                order=9,
                tags=["edge_case", "vendor", "unknown_vendor"],
            ),
            invoice_case(
                "demo_unapproved_vendor",
                "10_unapproved_vendor_quickfix.pdf",
                template="legacy_mono",
                pack="demo",
                vendor_name=QUICKFIX[0],
                vendor_tax_id=QUICKFIX[1],
                invoice_number="LFD-DEMO-1010",
                invoice_date=date(2026, 3, 24),
                due_date=date(2026, 4, 23),
                po_number="PO-2026-006",
                items=[L("Cleaning Consumables", "2", "1000")],
                date_format="dmy_slash",
                decision="REJECTED",
                expected_findings=["VENDOR_NOT_APPROVED"],
                order=10,
                tags=["edge_case", "vendor", "unapproved_vendor", "legacy_mono"],
            ),
            invoice_case(
                "demo_closed_po",
                "11_closed_po_horizon.pdf",
                template="service_invoice",
                pack="demo",
                vendor_name=HORIZON[0],
                vendor_tax_id=HORIZON[1],
                invoice_number="LFD-DEMO-1011",
                invoice_date=date(2026, 3, 25),
                due_date=date(2026, 4, 24),
                po_number="PO-2026-007",
                items=[L("Safety Gloves (Pack of 12)", "5", "600")],
                decision="REJECTED",
                expected_findings=["PO_NOT_APPROVED"],
                order=11,
                tags=["edge_case", "po", "closed_po", "service_invoice"],
            ),
            invoice_case(
                "demo_multipage",
                "12_multipage_invoice.pdf",
                template="multipage",
                pack="demo",
                vendor_name=HORIZON[0],
                vendor_tax_id=HORIZON[1],
                invoice_number="LFD-DEMO-1012",
                invoice_date=date(2026, 3, 26),
                due_date=date(2026, 4, 25),
                po_number="PO-2026-002",
                items=[
                    L("Industrial Bearing 6204", "6", "1250"),
                    L("Hydraulic Hose 1/2 inch", "4", "1500"),
                ],
                force_page_break_after=1,
                order=12,
                tags=["happy_path", "multipage", "layout"],
            ),
            invoice_case(
                "demo_degraded_scan",
                "13_degraded_scan_sunrise.pdf",
                template="classic_grid",
                pack="demo",
                vendor_name=SUNRISE[0],
                vendor_tax_id=SUNRISE[1],
                invoice_number="LFD-DEMO-1013",
                invoice_date=date(2026, 3, 27),
                due_date=date(2026, 4, 26),
                po_number="PO-2026-001",
                items=[
                    L("A4 Copy Paper (80 GSM)", "6", "250"),
                    L("Black Gel Pens (Pack of 10)", "4", "120"),
                ],
                scan="degraded",
                order=13,
                tags=["happy_path", "scanned", "ocr", "degraded_scan"],
            ),
            invoice_case(
                "demo_inferred_po",
                "14_missing_po_inferred_horizon.pdf",
                template="modern_minimal",
                pack="demo",
                vendor_name=HORIZON[0],
                vendor_tax_id=HORIZON[1],
                invoice_number="LFD-DEMO-1014",
                invoice_date=date(2026, 3, 28),
                due_date=date(2026, 4, 27),
                po_number=None,
                items=[L("Industrial Bearing 6204", "2", "1250")],
                expected_po_number="PO-2026-002",
                expected_findings=["PO_INFERRED"],
                order=14,
                tags=["edge_case", "po_inference", "info_only"],
            ),
        ]
    )

    split_sequence = "split_po_100k"
    split_subdir = "sequences/split_po_100k"
    split_base = dict(
        template="service_invoice",
        pack="sequences",
        subdir=split_subdir,
        vendor_name=SUNRISE[0],
        vendor_tax_id=SUNRISE[1],
        invoice_date=date(2026, 4, 1),
        due_date=date(2026, 5, 1),
        po_number="PO-2026-100",
        tax_rate_pct=D("0"),
        labels={"tax_label": "GST", "total_label": "Amount Due"},
        sequence=split_sequence,
        tags=["sequence", "split_po", "cumulative_consumption"],
    )
    cases.append(
        invoice_case(
            "split_po_30k",
            "01_service_invoice_30k.pdf",
            items=[L("Annual Maintenance Services", "30", "1000")],
            invoice_number="LFD-SEQ-3001",
            decision="APPROVED",
            order=1,
            **split_base,
        )
    )
    cases.append(
        invoice_case(
            "split_po_40k",
            "02_service_invoice_40k.pdf",
            items=[L("Annual Maintenance Services", "40", "1000")],
            invoice_number="LFD-SEQ-3002",
            decision="APPROVED",
            order=2,
            depends_on=("split_po_30k",),
            **split_base,
        )
    )
    cases.append(
        invoice_case(
            "split_po_50k",
            "03_service_invoice_50k.pdf",
            items=[L("Annual Maintenance Services", "50", "1000")],
            invoice_number="LFD-SEQ-3003",
            decision="REJECTED",
            expected_findings=["PO_BALANCE_EXCEEDED", "PO_LINE_QUANTITY_EXCEEDED"],
            order=3,
            depends_on=("split_po_40k",),
            **split_base,
        )
    )

    duplicate_sequence = "duplicate_pair"
    duplicate_source = invoice_case(
        "duplicate_base",
        "01_base_invoice.pdf",
        template="classic_grid",
        pack="sequences",
        subdir="sequences/duplicate_pair",
        vendor_name=SUNRISE[0],
        vendor_tax_id=SUNRISE[1],
        invoice_number="LFD-DUP-9001",
        invoice_date=date(2026, 4, 5),
        due_date=date(2026, 5, 5),
        po_number="PO-2026-001",
        items=[L("A4 Copy Paper (80 GSM)", "4", "250")],
        order=1,
        sequence=duplicate_sequence,
        tags=["sequence", "duplicate"],
    )
    cases.append(duplicate_source)
    cases.append(
        invoice_case(
            "duplicate_number",
            "02_duplicate_invoice_number.pdf",
            template="modern_minimal",
            pack="sequences",
            subdir="sequences/duplicate_pair",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-DUP-9001",
            invoice_date=date(2026, 4, 5),
            due_date=date(2026, 5, 5),
            po_number="PO-2026-001",
            items=[L("A4 Copy Paper (80 GSM)", "4", "250")],
            decision="REJECTED",
            expected_findings=["DUPLICATE_INVOICE_NUMBER"],
            order=2,
            sequence=duplicate_sequence,
            depends_on=("duplicate_base",),
            tags=["sequence", "duplicate", "duplicate_number"],
        )
    )
    cases.append(
        copy_case(
            duplicate_source,
            "duplicate_exact_file",
            "03_exact_file_copy.pdf",
            decision="REJECTED",
            expected_findings=["DUPLICATE_FILE", "DUPLICATE_INVOICE_NUMBER"],
            tags=["sequence", "duplicate", "duplicate_file"],
            order=3,
            sequence=duplicate_sequence,
            depends_on=("duplicate_base", "duplicate_number"),
        )
    )

    fuzzy_sequence = "fuzzy_duplicate"
    fuzzy_source = invoice_case(
        "fuzzy_base",
        "01_base_invoice.pdf",
        template="classic_grid",
        pack="sequences",
        subdir="sequences/fuzzy_duplicate",
        vendor_name=SUNRISE[0],
        vendor_tax_id=SUNRISE[1],
        invoice_number="LFD-FUZZ-7001",
        invoice_date=date(2026, 4, 10),
        due_date=date(2026, 5, 10),
        po_number="PO-2026-001",
        items=[L("A4 Copy Paper (80 GSM)", "5", "250")],
        order=1,
        sequence=fuzzy_sequence,
        tags=["sequence", "fuzzy_duplicate"],
    )
    cases.append(fuzzy_source)
    cases.append(
        invoice_case(
            "fuzzy_potential",
            "02_potential_duplicate.pdf",
            template="modern_minimal",
            pack="sequences",
            subdir="sequences/fuzzy_duplicate",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-FUZZ-7002",
            invoice_date=date(2026, 4, 10),
            due_date=date(2026, 5, 10),
            po_number="PO-2026-001",
            items=[L("A4 Copy Paper (80 GSM)", "5", "250")],
            decision="NEEDS_REVIEW",
            expected_findings=["POTENTIAL_DUPLICATE"],
            order=2,
            sequence=fuzzy_sequence,
            depends_on=("fuzzy_base",),
            tags=["sequence", "fuzzy_duplicate", "review"],
        )
    )

    reg: list[InvoiceSpec] = [
        invoice_case(
            "reg_date_dmy_slash",
            "01_date_dmy_slash.pdf",
            template="classic_grid",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-001",
            invoice_date=date(2026, 3, 15),
            due_date=date(2026, 4, 14),
            date_format="dmy_slash",
            po_number="PO-2026-001",
            items=[L("A4 Copy Paper (80 GSM)", "3", "250")],
            order=1,
            tags=["format", "date", "dmy_slash"],
        ),
        invoice_case(
            "reg_date_iso",
            "02_date_iso.pdf",
            template="modern_minimal",
            vendor_name=HORIZON[0],
            vendor_tax_id=HORIZON[1],
            invoice_number="LFD-REG-002",
            invoice_date=date(2026, 3, 16),
            due_date=date(2026, 4, 15),
            date_format="iso",
            po_number="PO-2026-002",
            items=[L("Industrial Bearing 6204", "1", "1250")],
            order=2,
            tags=["format", "date", "iso"],
        ),
        invoice_case(
            "reg_date_mdy_short",
            "03_date_mdy_short.pdf",
            template="utility_bill",
            vendor_name=APEX[0],
            vendor_tax_id=APEX[1],
            invoice_number="LFD-REG-003",
            invoice_date=date(2026, 3, 17),
            due_date=date(2026, 4, 16),
            date_format="mdy_short",
            po_number="PO-2026-004",
            items=[L("Office Cleaning - December 2026", "1", "45000")],
            order=3,
            tags=["format", "date", "mdy_short", "utility_bill"],
        ),
        invoice_case(
            "reg_modern_wrapped_description",
            "04_wrapped_description.pdf",
            template="split_blocks",
            vendor_name=APEX[0],
            vendor_tax_id=APEX[1],
            invoice_number="LFD-REG-004",
            invoice_date=date(2026, 3, 18),
            due_date=date(2026, 4, 17),
            po_number="PO-2026-004",
            items=[L("Office Cleaning - December 2026", "1", "45000")],
            table_desc_width=124,
            order=4,
            tags=["layout", "wrapped_description", "split_blocks"],
        ),
        invoice_case(
            "reg_dense_retail",
            "05_dense_retail_letter.pdf",
            template="dense_retail",
            vendor_name=HORIZON[0],
            vendor_tax_id=HORIZON[1],
            invoice_number="LFD-REG-005",
            invoice_date=date(2026, 3, 19),
            due_date=date(2026, 4, 18),
            po_number="PO-2026-002",
            items=[
                L("Industrial Bearing 6204", "3", "1250"),
                L("Hydraulic Hose 1/2 inch", "2", "1500"),
            ],
            order=5,
            tags=["layout", "dense_retail", "Letter"],
        ),
        invoice_case(
            "reg_service_apex",
            "06_service_invoice_apex.pdf",
            template="service_invoice",
            vendor_name=APEX[0],
            vendor_tax_id=APEX[1],
            invoice_number="LFD-REG-006",
            invoice_date=date(2026, 3, 20),
            due_date=date(2026, 4, 19),
            po_number="PO-2026-004",
            items=[L("Office Cleaning - December 2026", "1", "45000")],
            order=6,
            tags=["layout", "service_invoice"],
        ),
        invoice_case(
            "reg_legacy_indian",
            "07_legacy_indian_numbering.pdf",
            template="legacy_mono",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-007",
            invoice_date=date(2026, 3, 21),
            due_date=date(2026, 4, 20),
            date_format="dmy_slash",
            po_number="PO-2026-100",
            items=[L("Annual Maintenance Services", "100", "1000")],
            tax_rate_pct=D("0"),
            indian_numbers=True,
            order=7,
            tags=["layout", "legacy_mono", "indian_numbering"],
        ),
        invoice_case(
            "reg_utility_apex",
            "08_utility_bill_apex.pdf",
            template="utility_bill",
            vendor_name=APEX[0],
            vendor_tax_id=APEX[1],
            invoice_number="LFD-REG-008",
            invoice_date=date(2026, 3, 22),
            due_date=date(2026, 4, 21),
            po_number="PO-2026-004",
            items=[L("Office Cleaning - December 2026", "1", "45000")],
            labels={"tax_label": "Sales Tax"},
            order=8,
            tags=["layout", "utility_bill"],
        ),
        invoice_case(
            "reg_tax_vat",
            "09_tax_label_vat.pdf",
            template="classic_grid",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-009",
            invoice_date=date(2026, 3, 23),
            due_date=date(2026, 4, 22),
            po_number="PO-2026-001",
            items=[L("A4 Copy Paper (80 GSM)", "2", "250")],
            labels={"tax_label": "VAT"},
            order=9,
            tags=["format", "tax_label", "VAT"],
        ),
        invoice_case(
            "reg_tax_sales",
            "10_tax_label_sales_tax.pdf",
            template="modern_minimal",
            vendor_name=HORIZON[0],
            vendor_tax_id=HORIZON[1],
            invoice_number="LFD-REG-010",
            invoice_date=date(2026, 3, 24),
            due_date=date(2026, 4, 23),
            po_number="PO-2026-002",
            items=[L("Industrial Bearing 6204", "2", "1250")],
            labels={"tax_label": "Sales Tax"},
            order=10,
            tags=["format", "tax_label", "sales_tax"],
        ),
        invoice_case(
            "reg_currency_usd",
            "11_currency_mismatch_usd.pdf",
            template="classic_grid",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-011",
            invoice_date=date(2026, 3, 25),
            due_date=date(2026, 4, 24),
            po_number="PO-2026-001",
            currency="USD",
            items=[L("A4 Copy Paper (80 GSM)", "2", "250")],
            decision="REJECTED",
            expected_findings=["PO_CURRENCY_MISMATCH"],
            order=11,
            tags=["edge_case", "currency", "currency_mismatch"],
        ),
        invoice_case(
            "reg_currency_eur_unknown",
            "12_unknown_vendor_eur.pdf",
            template="modern_minimal",
            vendor_name="Helios Energy Services",
            vendor_tax_id="27AAHES1234E1Z9",
            invoice_number="LFD-REG-012",
            invoice_date=date(2026, 3, 26),
            due_date=date(2026, 4, 25),
            po_number=None,
            currency="EUR",
            items=[L("Energy Supply", "1", "1000")],
            tax_rate_pct=D("19"),
            decision="NEEDS_REVIEW",
            expected_findings=["UNKNOWN_VENDOR", "PO_NOT_IDENTIFIED"],
            order=12,
            tags=["edge_case", "currency", "EUR", "unknown_vendor"],
        ),
        invoice_case(
            "reg_vendor_name_variant",
            "13_vendor_name_variant.pdf",
            template="classic_grid",
            vendor_name="Sunrise Office Supply Pvt Ltd",
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-013",
            invoice_date=date(2026, 3, 27),
            due_date=date(2026, 4, 26),
            po_number="PO-2026-001",
            items=[L("A4 Copy Paper (80 GSM)", "2", "250")],
            expected_findings=["VENDOR_NAME_VARIATION"],
            order=13,
            tags=["edge_case", "vendor", "name_variant"],
        ),
        invoice_case(
            "reg_vendor_tax_conflict",
            "14_vendor_tax_conflict.pdf",
            template="classic_grid",
            vendor_name=SUNRISE[0],
            vendor_tax_id=HORIZON[1],
            invoice_number="LFD-REG-014",
            invoice_date=date(2026, 3, 28),
            due_date=date(2026, 4, 27),
            po_number="PO-2026-001",
            items=[L("A4 Copy Paper (80 GSM)", "2", "250")],
            decision="NEEDS_REVIEW",
            expected_findings=["VENDOR_IDENTITY_CONFLICT", "PO_VENDOR_UNVERIFIED"],
            order=14,
            tags=["edge_case", "vendor", "tax_conflict"],
        ),
        invoice_case(
            "reg_vendor_unknown_tax",
            "15_vendor_unknown_tax_id.pdf",
            template="classic_grid",
            vendor_name=SUNRISE[0],
            vendor_tax_id="27AAACS9999F1Z9",
            invoice_number="LFD-REG-015",
            invoice_date=date(2026, 3, 29),
            due_date=date(2026, 4, 28),
            po_number="PO-2026-001",
            items=[L("A4 Copy Paper (80 GSM)", "2", "250")],
            decision="NEEDS_REVIEW",
            expected_findings=["VENDOR_TAX_ID_MISMATCH", "PO_VENDOR_UNVERIFIED"],
            order=15,
            tags=["edge_case", "vendor", "tax_mismatch"],
        ),
        invoice_case(
            "reg_vendor_fuzzy_no_tax",
            "16_vendor_fuzzy_no_tax_id.pdf",
            template="modern_minimal",
            vendor_name="Sunrise Office Supply Pvt Ltd",
            vendor_tax_id=None,
            invoice_number="LFD-REG-016",
            invoice_date=date(2026, 3, 30),
            due_date=date(2026, 4, 29),
            po_number="PO-2026-001",
            items=[L("A4 Copy Paper (80 GSM)", "2", "250")],
            decision="NEEDS_REVIEW",
            expected_findings=["VENDOR_FUZZY_MATCH"],
            order=16,
            tags=["edge_case", "vendor", "fuzzy_vendor"],
        ),
        invoice_case(
            "reg_suspended_vendor",
            "17_suspended_vendor_legacy.pdf",
            template="service_invoice",
            vendor_name=LEGACY[0],
            vendor_tax_id=LEGACY[1],
            invoice_number="LFD-REG-017",
            invoice_date=date(2026, 3, 31),
            due_date=date(2026, 4, 30),
            po_number=None,
            items=[L("Printing Services", "1", "5000")],
            decision="REJECTED",
            expected_findings=["VENDOR_NOT_APPROVED", "PO_NOT_IDENTIFIED"],
            order=17,
            tags=["edge_case", "vendor", "suspended_vendor"],
        ),
        invoice_case(
            "reg_po_not_found",
            "18_po_not_found.pdf",
            template="classic_grid",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-018",
            invoice_date=date(2026, 4, 1),
            due_date=date(2026, 5, 1),
            po_number="PO-9999-999",
            items=[L("A4 Copy Paper (80 GSM)", "2", "250")],
            decision="REJECTED",
            expected_findings=["PO_NOT_FOUND"],
            order=18,
            tags=["edge_case", "po", "not_found"],
        ),
        invoice_case(
            "reg_po_vendor_mismatch",
            "19_po_vendor_mismatch.pdf",
            template="classic_grid",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-019",
            invoice_date=date(2026, 4, 2),
            due_date=date(2026, 5, 2),
            po_number="PO-2026-002",
            items=[L("A4 Copy Paper (80 GSM)", "2", "250")],
            decision="REJECTED",
            expected_findings=["PO_VENDOR_MISMATCH"],
            order=19,
            tags=["edge_case", "po", "vendor_mismatch"],
        ),
        invoice_case(
            "reg_line_not_on_po",
            "20_line_item_not_on_po.pdf",
            template="classic_grid",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-020",
            invoice_date=date(2026, 4, 3),
            due_date=date(2026, 5, 3),
            po_number="PO-2026-001",
            items=[L("Whiteboard Markers (Pack of 4)", "5", "100")],
            decision="NEEDS_REVIEW",
            expected_findings=["LINE_ITEM_NOT_ON_PO"],
            order=20,
            tags=["edge_case", "reconciliation", "unmatched_line"],
        ),
        invoice_case(
            "reg_quantity_exceeded",
            "21_quantity_exceeded.pdf",
            template="classic_grid",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-021",
            invoice_date=date(2026, 4, 4),
            due_date=date(2026, 5, 4),
            po_number="PO-2026-001",
            items=[L("A4 Copy Paper (80 GSM)", "110", "250")],
            decision="REJECTED",
            expected_findings=["PO_LINE_QUANTITY_EXCEEDED"],
            order=21,
            tags=["edge_case", "reconciliation", "quantity_exceeded"],
        ),
        invoice_case(
            "reg_price_over_material",
            "22_price_variance_material.pdf",
            template="classic_grid",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-022",
            invoice_date=date(2026, 4, 5),
            due_date=date(2026, 5, 5),
            po_number="PO-2026-001",
            items=[L("A4 Copy Paper (80 GSM)", "10", "276")],
            decision="REJECTED",
            expected_findings=["UNIT_PRICE_VARIANCE"],
            order=22,
            tags=["edge_case", "reconciliation", "price_variance"],
        ),
        invoice_case(
            "reg_total_mismatch",
            "23_invoice_total_mismatch.pdf",
            template="modern_minimal",
            vendor_name=HORIZON[0],
            vendor_tax_id=HORIZON[1],
            invoice_number="LFD-REG-023",
            invoice_date=date(2026, 4, 6),
            due_date=date(2026, 5, 6),
            po_number="PO-2026-002",
            items=[L("Industrial Bearing 6204", "2", "1250")],
            subtotal=D("2500"),
            tax_amount=D("450"),
            total_amount=D("3000"),
            decision="NEEDS_REVIEW",
            expected_findings=["INVOICE_TOTAL_MISMATCH"],
            order=23,
            tags=["edge_case", "validation", "total_mismatch"],
        ),
        invoice_case(
            "reg_line_total_mismatch",
            "24_line_total_mismatch.pdf",
            template="classic_grid",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-024",
            invoice_date=date(2026, 4, 7),
            due_date=date(2026, 5, 7),
            po_number="PO-2026-001",
            items=[L("A4 Copy Paper (80 GSM)", "2", "250", "550")],
            subtotal=D("550"),
            tax_amount=D("99"),
            total_amount=D("649"),
            decision="NEEDS_REVIEW",
            expected_findings=["LINE_TOTAL_MISMATCH"],
            order=24,
            tags=["edge_case", "validation", "line_total_mismatch"],
        ),
        invoice_case(
            "reg_missing_tax",
            "25_missing_tax_amount.pdf",
            template="classic_grid",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-025",
            invoice_date=date(2026, 4, 8),
            due_date=date(2026, 5, 8),
            po_number="PO-2026-001",
            items=[L("A4 Copy Paper (80 GSM)", "2", "250")],
            tax_amount=None,
            total_amount=D("500"),
            decision="NEEDS_REVIEW",
            expected_findings=["MISSING_TAX_AMOUNT"],
            order=25,
            tags=["edge_case", "missing_info", "missing_tax"],
        ),
        invoice_case(
            "reg_missing_total",
            "26_missing_total_amount.pdf",
            template="modern_minimal",
            vendor_name=HORIZON[0],
            vendor_tax_id=HORIZON[1],
            invoice_number="LFD-REG-026",
            invoice_date=date(2026, 4, 9),
            due_date=date(2026, 5, 9),
            po_number="PO-2026-002",
            items=[L("Industrial Bearing 6204", "2", "1250")],
            total_amount=None,
            decision="NEEDS_REVIEW",
            expected_findings=["MISSING_TOTAL_AMOUNT"],
            order=26,
            tags=["edge_case", "missing_info", "missing_total"],
        ),
        invoice_case(
            "reg_missing_date",
            "27_missing_invoice_date.pdf",
            template="classic_grid",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-027",
            invoice_date=None,
            due_date=date(2026, 5, 10),
            po_number="PO-2026-001",
            items=[L("A4 Copy Paper (80 GSM)", "2", "250")],
            decision="NEEDS_REVIEW",
            expected_findings=["MISSING_INVOICE_DATE"],
            order=27,
            tags=["edge_case", "missing_info", "missing_date"],
        ),
        invoice_case(
            "reg_embedded_tax_total",
            "28_tax_inclusive_total_only.pdf",
            template="modern_minimal",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-028",
            invoice_date=date(2026, 4, 11),
            due_date=date(2026, 5, 11),
            po_number="PO-2026-001",
            items=[L("A4 Copy Paper (80 GSM)", "2", "250")],
            subtotal=None,
            tax_amount=None,
            total_amount=D("590"),
            labels={"total_label": "Total (incl. GST)"},
            decision="NEEDS_REVIEW",
            expected_findings=["MISSING_SUBTOTAL", "MISSING_TAX_AMOUNT"],
            notes=("Tax is included in the total shown above.",),
            order=28,
            tags=["edge_case", "tax_embedded", "missing_info"],
        ),
        invoice_case(
            "reg_fallback_no_header",
            "29_no_table_header_fallback.pdf",
            template="classic_grid",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-029",
            invoice_date=date(2026, 4, 12),
            due_date=date(2026, 5, 12),
            po_number="PO-2026-001",
            items=[
                L("A4 Copy Paper (80 GSM)", "3", "250"),
                L("Black Gel Pens (Pack of 10)", "2", "120"),
            ],
            omit_table_header=True,
            order=29,
            tags=["format", "no_table_header", "fallback_parser"],
        ),
        invoice_case(
            "reg_missing_currency",
            "30_missing_currency.pdf",
            template="classic_grid",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-030",
            invoice_date=date(2026, 4, 13),
            due_date=date(2026, 5, 13),
            po_number="PO-2026-001",
            currency=None,
            items=[L("A4 Copy Paper (80 GSM)", "2", "250")],
            subtotal=D("500"),
            tax_amount=D("90"),
            total_amount=D("590"),
            decision="NEEDS_REVIEW",
            expected_findings=["MISSING_CURRENCY", "PO_CURRENCY_UNVERIFIED"],
            order=30,
            tags=["edge_case", "missing_info", "missing_currency"],
        ),
        invoice_case(
            "reg_po_balance_review",
            "31_po_balance_review_boundary.pdf",
            template="service_invoice",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-031",
            invoice_date=date(2026, 4, 14),
            due_date=date(2026, 5, 14),
            po_number="PO-2026-100",
            items=[L("Annual Maintenance Services", "101", "1000")],
            tax_rate_pct=D("0"),
            decision="NEEDS_REVIEW",
            expected_findings=["PO_BALANCE_EXCEEDED", "PO_LINE_QUANTITY_EXCEEDED"],
            order=31,
            tags=["edge_case", "reconciliation", "balance_tolerance"],
        ),
        invoice_case(
            "reg_po_balance_hard",
            "32_po_balance_beyond_tolerance.pdf",
            template="service_invoice",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-032",
            invoice_date=date(2026, 4, 15),
            due_date=date(2026, 5, 15),
            po_number="PO-2026-100",
            items=[L("Annual Maintenance Services", "103", "1000")],
            tax_rate_pct=D("0"),
            decision="REJECTED",
            expected_findings=["PO_BALANCE_EXCEEDED", "PO_LINE_QUANTITY_EXCEEDED"],
            order=32,
            tags=["edge_case", "reconciliation", "balance_exceeded"],
        ),
        invoice_case(
            "reg_scan_dense_retail",
            "33_scanned_dense_retail.pdf",
            template="dense_retail",
            vendor_name=HORIZON[0],
            vendor_tax_id=HORIZON[1],
            invoice_number="LFD-REG-033",
            invoice_date=date(2026, 4, 16),
            due_date=date(2026, 5, 16),
            po_number="PO-2026-002",
            items=[
                L("Industrial Bearing 6204", "2", "1250"),
                L("Hydraulic Hose 1/2 inch", "1", "1500"),
            ],
            scan="clean",
            order=33,
            tags=["scanned", "ocr", "dense_retail", "clean_scan"],
        ),
        invoice_case(
            "reg_scan_split_degraded",
            "34_scanned_degraded_split.pdf",
            template="split_blocks",
            vendor_name=SUNRISE[0],
            vendor_tax_id=SUNRISE[1],
            invoice_number="LFD-REG-034",
            invoice_date=date(2026, 4, 17),
            due_date=date(2026, 5, 17),
            po_number="PO-2026-001",
            items=[
                L("A4 Copy Paper (80 GSM)", "4", "250"),
                L("Black Gel Pens (Pack of 10)", "2", "120"),
            ],
            scan="degraded",
            order=34,
            tags=["scanned", "ocr", "degraded_scan", "split_blocks"],
        ),
        invoice_case(
            "reg_multipage_service",
            "35_multipage_service_invoice.pdf",
            template="multipage",
            vendor_name=HORIZON[0],
            vendor_tax_id=HORIZON[1],
            invoice_number="LFD-REG-035",
            invoice_date=date(2026, 4, 18),
            due_date=date(2026, 5, 18),
            po_number="PO-2026-002",
            items=[
                L("Industrial Bearing 6204", "3", "1250"),
                L("Hydraulic Hose 1/2 inch", "2", "1500"),
            ],
            force_page_break_after=1,
            order=35,
            tags=["layout", "multipage"],
        ),
    ]
    for case in reg:
        object.__setattr__(case, "pack", "regression")
        object.__setattr__(case, "subdir", "regression")
    cases.extend(reg)

    cases.extend(
        [
            error_case(
                "error_not_pdf",
                "not_a_pdf.pdf",
                error_kind="not_pdf",
                expected_upload_error="INVALID_PDF",
                expected_run_status="UPLOAD_REJECTED",
                tags=["errors", "upload_validation"],
                order=1,
            ),
            error_case(
                "error_empty",
                "empty.pdf",
                error_kind="empty_pdf",
                expected_upload_error="EMPTY_FILE",
                expected_run_status="UPLOAD_REJECTED",
                tags=["errors", "upload_validation"],
                order=2,
            ),
            error_case(
                "error_oversized",
                "oversized_upload.pdf",
                error_kind="oversized_pdf",
                expected_upload_error="FILE_TOO_LARGE",
                expected_run_status="UPLOAD_REJECTED",
                tags=["errors", "upload_validation", "large_file"],
                order=3,
            ),
            error_case(
                "error_corrupt",
                "corrupt_unreadable.pdf",
                error_kind="corrupt_pdf",
                expected_run_status="FAILED",
                expected_failure_stage="extraction",
                expected_error_code="PDF_EMPTY",
                tags=["errors", "processing_failure"],
                expected_findings=["EXTRACTION_FAILED"],
                order=4,
            ),
            error_case(
                "error_encrypted",
                "encrypted_invoice.pdf",
                error_kind="encrypted_pdf",
                expected_run_status="FAILED",
                expected_failure_stage="extraction",
                expected_error_code="PDF_ENCRYPTED",
                tags=["errors", "processing_failure"],
                expected_findings=["EXTRACTION_FAILED"],
                order=5,
            ),
            error_case(
                "error_too_many_pages",
                "too_many_pages.pdf",
                error_kind="too_many_pages",
                expected_run_status="FAILED",
                expected_failure_stage="extraction",
                expected_error_code="PDF_TOO_MANY_PAGES",
                tags=["errors", "processing_failure"],
                expected_findings=["EXTRACTION_FAILED"],
                order=6,
            ),
        ]
    )
    return cases


def build_extraction(spec: InvoiceSpec) -> dict[str, Any]:
    return {
        "vendor_name": spec.vendor_name,
        "vendor_tax_id": spec.vendor_tax_id,
        "invoice_number": spec.invoice_number,
        "invoice_date": spec.invoice_date.isoformat() if spec.invoice_date else None,
        "due_date": spec.due_date.isoformat() if spec.due_date else None,
        "po_number": spec.po_number,
        "currency": spec.currency,
        "subtotal": decimal_text(spec.subtotal),
        "tax_amount": decimal_text(spec.tax_amount),
        "total_amount": decimal_text(spec.total_amount),
        "line_items": [
            {
                "description": item.description,
                "quantity": qty_text(item.quantity),
                "unit_price": decimal_text(item.unit_price),
                "total": decimal_text(item.resolved_total()),
            }
            for item in spec.items
        ],
    }


def case_manifest_entry(
    spec: InvoiceSpec,
    *,
    sha256: str,
    size_bytes: int,
    extraction: dict[str, Any] | None,
) -> dict[str, Any]:
    is_error = spec.error_kind is not None
    po_consumption = None
    if not is_error and spec.decision == "APPROVED" and spec.resolved_po_number and spec.total_amount is not None:
        po_consumption = {
            "po_number": spec.resolved_po_number,
            "amount": decimal_text(spec.total_amount),
        }
    expected = {
        "run_status": spec.expected_run_status,
        "decision": None if is_error else spec.decision,
        "findings": list(spec.expected_findings),
        "po_consumption": po_consumption,
        "extraction": None if is_error else extraction,
        "upload_error": spec.expected_upload_error,
        "failure_stage": spec.expected_failure_stage,
        "error_code": spec.expected_error_code,
        "requires_clean_db": spec.requires_clean_db,
        "depends_on": list(spec.depends_on),
        "source_case_id": spec.source_case_id,
    }
    return {
        "id": spec.case_id,
        "filename": spec.filename,
        "path": f"{spec.subdir}/{spec.filename}",
        "pack": spec.pack,
        "subdir": spec.subdir,
        "order": spec.order,
        "sequence": spec.sequence,
        "template": spec.effective_template,
        "scan": spec.scan,
        "error_kind": spec.error_kind,
        "currency": spec.currency,
        "tags": list(spec.tags),
        "sha256": sha256,
        "size_bytes": size_bytes,
        "expected": expected,
    }


def write_readme(cases: Sequence[InvoiceSpec], output_dir: Path) -> None:
    lines = [
        "# LedgerFlow Invoice Lab",
        "",
        "Synthetic invoice dataset generated by `scripts/generate_invoice_dataset.py`.",
        "The existing `sample_data/invoices/` fixtures are not modified.",
        "",
        "## Ground truth",
        "",
        "`manifest.json` is the source of truth for expected extraction fields, decisions, finding codes, PO consumption, sequence order, and reset requirements.",
        "Each case lists the expected finding codes for its run.",
        "",
        "## How to use",
        "",
        "1. Generate the dataset from the backend container:",
        "   `docker compose exec -T backend python /scripts/generate_invoice_dataset.py --output /sample_data/invoice_lab`",
        "2. Validate files and manifest:",
        "   `docker compose exec -T backend python /scripts/verify_invoice_dataset.py --root /sample_data/invoice_lab`",
        "3. For a clean run against local seeded data, start from a fresh database (`docker compose down -v` then `docker compose up -d --build`) and upload files in order.",
        "4. For independent regression cases, reset the database before each case marked `requires_clean_db: true`.",
        "5. Sequences must be uploaded in listed order. Duplicate sequences rely on the earlier invoice remaining in the database.",
        "",
        "The deployed Render prototype shares one database; do not use the demo sequence there without resetting/clearing data first.",
        "",
        "## Cases",
        "",
        "| # | Pack | Path | Template | Expected | Key findings | Clean DB |",
        "|---:|---|---|---|---|---|---|",
    ]
    ordered = sorted(
        enumerate(cases),
        key=lambda pair: (
            0 if pair[1].pack == "demo" else 1 if pair[1].subdir.startswith("sequences/") else 2 if pair[1].pack == "regression" else 3,
            pair[1].sequence or "",
            pair[1].order,
            pair[0],
        ),
    )
    for index, (_, case) in enumerate(ordered, start=1):
        expected = "upload rejected" if case.expected_upload_error else "failed" if case.expected_run_status == "FAILED" else case.decision or "-"
        findings = ", ".join(case.expected_findings) if case.expected_findings else "-"
        lines.append(
            f"| {index} | {case.pack} | `{case.subdir}/{case.filename}` | `{case.effective_template}` | {expected} | {findings} | {'yes' if case.requires_clean_db else 'no'} |"
        )
    lines.extend(
        [
            "",
            "## Demo order",
            "",
            "Upload `demo/` files in filename order on a clean seeded database; the demo batch is also designed to work sequentially without a reset between files.",
            "The duplicate and split-PO expectations are defined in their separate `sequences/` folders and require their listed order.",
            "",
            "## Notes",
            "",
            "- PDFs are synthetic; no customer or vendor data is real.",
            "- Scanned variants have no text layer and are intended to exercise OCR/Tesseract.",
            "- `errors/oversized_upload.pdf` is intentionally larger than the 10 MB upload limit.",
        ]
    )
    (output_dir / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def generate(output_dir: Path, seed: int) -> dict[str, Any]:
    cases = build_cases()
    ids = [case.case_id for case in cases]
    if len(ids) != len(set(ids)):
        duplicates = sorted({case_id for case_id in ids if ids.count(case_id) > 1})
        raise ValueError(f"Duplicate case IDs: {duplicates}")
    paths = [f"{case.subdir}/{case.filename}".lower() for case in cases]
    if len(paths) != len(set(paths)):
        raise ValueError("Duplicate output paths in dataset specification")

    if output_dir.exists():
        for child in output_dir.iterdir():
            if child.name in {"demo", "regression", "sequences", "errors", "manifest.json", "README.md"}:
                if child.is_dir():
                    shutil.rmtree(child)
                else:
                    child.unlink()
    output_dir.mkdir(parents=True, exist_ok=True)

    rendered: dict[str, bytes] = {}
    extractions: dict[str, dict[str, Any]] = {}
    entries: list[dict[str, Any]] = []

    for case in cases:
        destination = output_dir / case.subdir / case.filename
        destination.parent.mkdir(parents=True, exist_ok=True)
        if case.error_kind is not None:
            payload = build_error_bytes(case.error_kind, case)
        elif case.source_case_id is not None:
            if case.source_case_id not in rendered:
                raise ValueError(f"Source case {case.source_case_id} must be generated before {case.case_id}")
            payload = rendered[case.source_case_id]
        else:
            pdf = render_invoice_pdf(case)
            payload = apply_scan(
                pdf,
                mode=case.scan,
                dpi=case.scan_dpi,
                angle=case.scan_angle,
                noise=case.scan_noise,
                contrast=case.scan_contrast,
                seed=int(hashlib.sha256(case.case_id.encode("utf-8")).hexdigest()[:8], 16),
            ) if case.scan else pdf
        destination.write_bytes(payload)
        rendered[case.case_id] = payload
        if case.source_case_id is not None:
            extraction = extractions.get(case.source_case_id)
            if extraction is None:
                raise ValueError(f"Missing extraction source for {case.case_id}")
        elif case.error_kind is not None:
            extraction = None
        else:
            extraction = build_extraction(case)
            extractions[case.case_id] = extraction
        digest = hashlib.sha256(payload).hexdigest()
        entries.append(
            case_manifest_entry(
                case,
                sha256=digest,
                size_bytes=len(payload),
                extraction=extraction,
            )
        )

    entries.sort(
        key=lambda entry: (
            0 if entry["pack"] == "demo" else 1 if entry["subdir"].startswith("sequences/") else 2 if entry["pack"] == "regression" else 3,
            entry["sequence"] or "",
            entry["order"],
            entry["id"],
        )
    )
    counts = {
        pack: sum(1 for entry in entries if entry["pack"] == pack)
        for pack in ("demo", "sequences", "regression", "errors")
    }
    manifest = {
        "dataset": "ledgerflow-invoice-lab",
        "version": 1,
        "generator": "scripts/generate_invoice_dataset.py",
        "seed": seed,
        "case_count": len(entries),
        "counts": counts,
        "notes": [
            "Synthetic PDFs only; no real customer data.",
            "Each case lists the expected finding codes for its run.",
            "Reset the database before cases marked requires_clean_db=true and before each sequence.",
            "The oversized_upload.pdf error fixture exceeds the application's 10 MB upload limit.",
        ],
        "cases": entries,
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    write_readme(cases, output_dir)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the LedgerFlow synthetic invoice lab dataset.")
    parser.add_argument(
        "--output",
        default=str(Path(__file__).resolve().parent.parent / "sample_data" / "invoice_lab"),
        help="Output directory for the generated dataset.",
    )
    parser.add_argument("--seed", type=int, default=20261230)
    args = parser.parse_args()
    output_dir = Path(args.output)
    manifest = generate(output_dir, args.seed)
    print(
        f"Generated {manifest['case_count']} cases in {output_dir} "
        f"(demo={manifest['counts']['demo']}, sequences={manifest['counts']['sequences']}, "
        f"regression={manifest['counts']['regression']}, errors={manifest['counts']['errors']})"
    )


if __name__ == "__main__":
    main()
