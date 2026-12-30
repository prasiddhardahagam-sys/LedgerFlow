from __future__ import annotations

import argparse
import shutil
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

import fitz

FONT = "cour"
FONT_SIZE = 10
LINE_HEIGHT = 16
MARGIN_X = 50
MARGIN_TOP = 60
PAGE_BOTTOM = 790
DESC_WIDTH = 34
QTY_WIDTH = 8
PRICE_WIDTH = 12
AMOUNT_WIDTH = 14
TABLE_HEADER = (
    f"{'Description':<{DESC_WIDTH}}{'Qty':<{QTY_WIDTH}}"
    f"{'Unit Price':<{PRICE_WIDTH}}{'Amount':<{AMOUNT_WIDTH}}"
)


def money(value: Decimal) -> str:
    return f"{value:,.2f}"


def qty_text(value: Decimal) -> str:
    normalized = value.normalize()
    text = format(normalized, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


@dataclass
class Item:
    description: str
    quantity: Decimal
    unit_price: Decimal
    total: Decimal | None = None

    def line_total(self) -> Decimal:
        return self.total if self.total is not None else self.quantity * self.unit_price


@dataclass
class InvoiceSpec:
    filename: str
    vendor_name: str
    vendor_tax_id: str | None
    invoice_number: str | None
    invoice_date: str | None
    due_date: str | None
    po_number: str | None
    items: list[Item]
    subtotal: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    currency: str = "INR"
    tax_rate_pct: Decimal = Decimal("18")
    scanned: bool = False
    page_break_after: int | None = None
    extra_note: str | None = None
    omit_table_header: bool = False
    notes: list[str] = field(default_factory=list)


def D(value: str) -> Decimal:
    return Decimal(value)


def _add_text(page: fitz.Page, y: float, text: str, fontname: str = "helv") -> None:
    page.insert_text((MARGIN_X, y), text, fontname=fontname, fontsize=FONT_SIZE, color=(0, 0, 0))


def _render_text_page(
    doc: fitz.Document,
    spec: InvoiceSpec,
    *,
    continuation: bool = False,
) -> tuple[fitz.Page, float]:
    page = doc.new_page(width=595, height=842)
    y = MARGIN_TOP
    if not continuation:
        _add_text(page, y, f"Vendor: {spec.vendor_name}")
        y += LINE_HEIGHT + 4
        if spec.vendor_tax_id:
            _add_text(page, y, f"Vendor Tax ID: {spec.vendor_tax_id}")
            y += LINE_HEIGHT
        y += 6
        _add_text(page, y, "TAX INVOICE")
        y += LINE_HEIGHT + 6
        if spec.invoice_number is not None:
            _add_text(page, y, f"Invoice Number: {spec.invoice_number}")
            y += LINE_HEIGHT
        if spec.invoice_date is not None:
            _add_text(page, y, f"Invoice Date: {spec.invoice_date}")
            y += LINE_HEIGHT
        if spec.due_date is not None:
            _add_text(page, y, f"Due Date: {spec.due_date}")
            y += LINE_HEIGHT
        if spec.po_number is not None:
            _add_text(page, y, f"Purchase Order: {spec.po_number}")
            y += LINE_HEIGHT
        _add_text(page, y, f"Currency: {spec.currency}")
        y += LINE_HEIGHT + 8
    else:
        _add_text(page, y, "TAX INVOICE - CONTINUATION")
        y += LINE_HEIGHT + 8

    if not spec.omit_table_header:
        _add_text(page, y, TABLE_HEADER, fontname=FONT)
        y += LINE_HEIGHT
    return page, y


def _ensure_space(
    doc: fitz.Document,
    page: fitz.Page,
    y: float,
    spec: InvoiceSpec,
) -> tuple[fitz.Page, float]:
    if y <= PAGE_BOTTOM:
        return page, y
    new_page, new_y = _render_text_page(doc, spec, continuation=True)
    return new_page, new_y


def build_invoice_pdf(spec: InvoiceSpec) -> bytes:
    doc = fitz.open()
    page, y = _render_text_page(doc, spec)

    for index, item in enumerate(spec.items, start=1):
        if spec.page_break_after is not None and index == spec.page_break_after + 1:
            page, y = _render_text_page(doc, spec, continuation=True)
        else:
            page, y = _ensure_space(doc, page, y, spec)
        row = (
            f"{item.description[:DESC_WIDTH - 1]:<{DESC_WIDTH}}"
            f"{qty_text(item.quantity):<{QTY_WIDTH}}"
            f"{money(item.unit_price):<{PRICE_WIDTH}}"
            f"{money(item.line_total()):<{AMOUNT_WIDTH}}"
        )
        _add_text(page, y, row, fontname=FONT)
        y += LINE_HEIGHT

    page, y = _ensure_space(doc, page, y, spec)
    y += 4
    summary = [
        f"Subtotal: {spec.currency} {money(spec.subtotal)}",
        f"Tax (GST {spec.tax_rate_pct.normalize():f}%): {spec.currency} {money(spec.tax_amount)}",
        f"Total: {spec.currency} {money(spec.total_amount)}",
    ]
    for line in summary:
        page, y = _ensure_space(doc, page, y, spec)
        _add_text(page, y, line)
        y += LINE_HEIGHT

    if spec.extra_note:
        y += 4
        page, y = _ensure_space(doc, page, y, spec)
        _add_text(page, y, spec.extra_note)
        y += LINE_HEIGHT

    for note in spec.notes:
        page, y = _ensure_space(doc, page, y, spec)
        _add_text(page, y, note)
        y += LINE_HEIGHT

    data = doc.tobytes()
    doc.close()
    return data


def rasterize_pdf(pdf_bytes: bytes, *, dpi: int = 300) -> bytes:
    source = fitz.open(stream=pdf_bytes, filetype="pdf")
    output = fitz.open()
    for page in source:
        pixmap = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False)
        image_bytes = pixmap.tobytes("png")
        new_page = output.new_page(width=page.rect.width, height=page.rect.height)
        new_page.insert_image(new_page.rect, stream=image_bytes)
    data = output.tobytes()
    output.close()
    source.close()
    return data


def sample_specs() -> list[InvoiceSpec]:
    sunrise = "Sunrise Office Supplies Pvt Ltd"
    sunrise_tax = "27AABCS1234F1Z5"
    horizon = "Horizon Industrial Components Ltd"
    horizon_tax = "27AABCH5678K1Z2"

    return [
        InvoiceSpec(
            filename="01_clean_invoice_sunrise.pdf",
            vendor_name=sunrise,
            vendor_tax_id=sunrise_tax,
            invoice_number="INV-SUN-2026-1001",
            invoice_date="15 March 2026",
            due_date="14 April 2026",
            po_number="PO-2026-001",
            currency="INR",
            items=[
                Item("A4 Copy Paper (80 GSM)", D("60"), D("250"), D("15000")),
                Item("Black Gel Pens (Pack of 10)", D("50"), D("120"), D("6000")),
            ],
            subtotal=D("21000"),
            tax_amount=D("3780"),
            total_amount=D("24780"),
            tax_rate_pct=D("18"),
        ),
        InvoiceSpec(
            filename="02_clean_invoice_horizon.pdf",
            vendor_name=horizon,
            vendor_tax_id=horizon_tax,
            invoice_number="INV-HOR-2026-2001",
            invoice_date="16 March 2026",
            due_date="15 April 2026",
            po_number="PO-2026-002",
            currency="INR",
            items=[
                Item("Industrial Bearing 6204", D("25"), D("1250"), D("31250")),
                Item("Hydraulic Hose 1/2 inch", D("10"), D("1500"), D("15000")),
            ],
            subtotal=D("46250"),
            tax_amount=D("8325"),
            total_amount=D("54575"),
            tax_rate_pct=D("18"),
        ),
        InvoiceSpec(
            filename="03_scanned_clean_invoice_horizon.pdf",
            vendor_name=horizon,
            vendor_tax_id=horizon_tax,
            invoice_number="INV-HOR-2026-2002",
            invoice_date="17 March 2026",
            due_date="16 April 2026",
            po_number="PO-2026-002",
            currency="INR",
            items=[
                Item("Industrial Bearing 6204", D("5"), D("1250"), D("6250")),
                Item("Hydraulic Hose 1/2 inch", D("5"), D("1500"), D("7500")),
            ],
            subtotal=D("13750"),
            tax_amount=D("2475"),
            total_amount=D("16225"),
            tax_rate_pct=D("18"),
            scanned=True,
        ),
        InvoiceSpec(
            filename="04_po_limit_30k_sunrise.pdf",
            vendor_name=sunrise,
            vendor_tax_id=sunrise_tax,
            invoice_number="INV-SUN-2026-3001",
            invoice_date="18 March 2026",
            due_date="17 April 2026",
            po_number="PO-2026-100",
            currency="INR",
            items=[Item("Annual Maintenance Services", D("30"), D("1000"), D("30000"))],
            subtotal=D("30000"),
            tax_amount=D("0"),
            total_amount=D("30000"),
            tax_rate_pct=D("0"),
        ),
        InvoiceSpec(
            filename="05_po_limit_40k_sunrise.pdf",
            vendor_name=sunrise,
            vendor_tax_id=sunrise_tax,
            invoice_number="INV-SUN-2026-3002",
            invoice_date="19 March 2026",
            due_date="18 April 2026",
            po_number="PO-2026-100",
            currency="INR",
            items=[Item("Annual Maintenance Services", D("40"), D("1000"), D("40000"))],
            subtotal=D("40000"),
            tax_amount=D("0"),
            total_amount=D("40000"),
            tax_rate_pct=D("0"),
        ),
        InvoiceSpec(
            filename="06_po_limit_50k_sunrise.pdf",
            vendor_name=sunrise,
            vendor_tax_id=sunrise_tax,
            invoice_number="INV-SUN-2026-3003",
            invoice_date="20 March 2026",
            due_date="19 April 2026",
            po_number="PO-2026-100",
            currency="INR",
            items=[Item("Annual Maintenance Services", D("50"), D("1000"), D("50000"))],
            subtotal=D("50000"),
            tax_amount=D("0"),
            total_amount=D("50000"),
            tax_rate_pct=D("0"),
        ),
        InvoiceSpec(
            filename="07_price_variance_within_10pct.pdf",
            vendor_name=sunrise,
            vendor_tax_id=sunrise_tax,
            invoice_number="INV-SUN-2026-3004",
            invoice_date="21 March 2026",
            due_date="20 April 2026",
            po_number="PO-2026-001",
            currency="INR",
            items=[
                Item("A4 Copy Paper (80 GSM)", D("10"), D("260"), D("2600")),
                Item("Black Gel Pens (Pack of 10)", D("5"), D("120"), D("600")),
            ],
            subtotal=D("3200"),
            tax_amount=D("576"),
            total_amount=D("3776"),
            tax_rate_pct=D("18"),
        ),
        InvoiceSpec(
            filename="08_price_variance_over_10pct.pdf",
            vendor_name=sunrise,
            vendor_tax_id=sunrise_tax,
            invoice_number="INV-SUN-2026-3005",
            invoice_date="22 March 2026",
            due_date="21 April 2026",
            po_number="PO-2026-001",
            currency="INR",
            items=[Item("A4 Copy Paper (80 GSM)", D("10"), D("300"), D("3000"))],
            subtotal=D("3000"),
            tax_amount=D("540"),
            total_amount=D("3540"),
            tax_rate_pct=D("18"),
        ),
        InvoiceSpec(
            filename="09_amount_mismatch_total.pdf",
            vendor_name=sunrise,
            vendor_tax_id=sunrise_tax,
            invoice_number="INV-SUN-2026-3006",
            invoice_date="23 March 2026",
            due_date="22 April 2026",
            po_number="PO-2026-001",
            currency="INR",
            items=[
                Item("A4 Copy Paper (80 GSM)", D("10"), D("250"), D("2500")),
                Item("Black Gel Pens (Pack of 10)", D("5"), D("120"), D("600")),
            ],
            subtotal=D("3100"),
            tax_amount=D("558"),
            total_amount=D("4000"),
            tax_rate_pct=D("18"),
            notes=["Stated total does not match printed subtotal plus tax."],
        ),
        InvoiceSpec(
            filename="10_tax_mismatch.pdf",
            vendor_name=sunrise,
            vendor_tax_id=sunrise_tax,
            invoice_number="INV-SUN-2026-3007",
            invoice_date="24 March 2026",
            due_date="23 April 2026",
            po_number="PO-2026-001",
            currency="INR",
            items=[
                Item("A4 Copy Paper (80 GSM)", D("10"), D("250"), D("2500")),
                Item("Black Gel Pens (Pack of 10)", D("5"), D("120"), D("600")),
            ],
            subtotal=D("3100"),
            tax_amount=D("372"),
            total_amount=D("3472"),
            tax_rate_pct=D("12"),
        ),
        InvoiceSpec(
            filename="11_duplicate_invoice_sunrise.pdf",
            vendor_name=sunrise,
            vendor_tax_id=sunrise_tax,
            invoice_number="INV-SUN-2026-1001",
            invoice_date="15 March 2026",
            due_date="14 April 2026",
            po_number="PO-2026-001",
            currency="INR",
            items=[
                Item("A4 Copy Paper (80 GSM)", D("60"), D("250"), D("15000")),
                Item("Black Gel Pens (Pack of 10)", D("50"), D("120"), D("6000")),
            ],
            subtotal=D("21000"),
            tax_amount=D("3780"),
            total_amount=D("24780"),
            tax_rate_pct=D("18"),
            extra_note="DUPLICATE SUBMISSION COPY",
        ),
        InvoiceSpec(
            filename="12_unknown_vendor.pdf",
            vendor_name="Acme Supplies",
            vendor_tax_id="27AAACA9999A1Z9",
            invoice_number="INV-ACM-2026-0001",
            invoice_date="25 March 2026",
            due_date="24 April 2026",
            po_number=None,
            currency="INR",
            items=[Item("Cleaning Cloth (10 pack)", D("5"), D("100"), D("500"))],
            subtotal=D("500"),
            tax_amount=D("90"),
            total_amount=D("590"),
            tax_rate_pct=D("18"),
        ),
        InvoiceSpec(
            filename="13_unapproved_vendor_quickfix.pdf",
            vendor_name="QuickFix Traders",
            vendor_tax_id="07AAQCF9012L1Z8",
            invoice_number="INV-QF-2026-4001",
            invoice_date="26 March 2026",
            due_date="25 April 2026",
            po_number="PO-2026-006",
            currency="INR",
            items=[Item("Cleaning Consumables", D("5"), D("1000"), D("5000"))],
            subtotal=D("5000"),
            tax_amount=D("900"),
            total_amount=D("5900"),
            tax_rate_pct=D("18"),
        ),
        InvoiceSpec(
            filename="14_po_not_found.pdf",
            vendor_name=sunrise,
            vendor_tax_id=sunrise_tax,
            invoice_number="INV-SUN-2026-3008",
            invoice_date="27 March 2026",
            due_date="26 April 2026",
            po_number="PO-9999-999",
            currency="INR",
            items=[
                Item("A4 Copy Paper (80 GSM)", D("10"), D("250"), D("2500")),
                Item("Black Gel Pens (Pack of 10)", D("5"), D("120"), D("600")),
            ],
            subtotal=D("3100"),
            tax_amount=D("558"),
            total_amount=D("3658"),
            tax_rate_pct=D("18"),
        ),
        InvoiceSpec(
            filename="15_missing_po_infer_horizon.pdf",
            vendor_name=horizon,
            vendor_tax_id=horizon_tax,
            invoice_number="INV-HOR-2026-2003",
            invoice_date="28 March 2026",
            due_date="27 April 2026",
            po_number=None,
            currency="INR",
            items=[
                Item("Industrial Bearing 6204", D("5"), D("1250"), D("6250")),
                Item("Hydraulic Hose 1/2 inch", D("2"), D("1500"), D("3000")),
            ],
            subtotal=D("9250"),
            tax_amount=D("1665"),
            total_amount=D("10915"),
            tax_rate_pct=D("18"),
        ),
        InvoiceSpec(
            filename="16_missing_po_ambiguous_sunrise.pdf",
            vendor_name=sunrise,
            vendor_tax_id=sunrise_tax,
            invoice_number="INV-SUN-2026-3009",
            invoice_date="29 March 2026",
            due_date="28 April 2026",
            po_number=None,
            currency="INR",
            items=[Item("Black Gel Pens (Pack of 10)", D("10"), D("120"), D("1200"))],
            subtotal=D("1200"),
            tax_amount=D("216"),
            total_amount=D("1416"),
            tax_rate_pct=D("18"),
        ),
        InvoiceSpec(
            filename="17_missing_invoice_number.pdf",
            vendor_name=sunrise,
            vendor_tax_id=sunrise_tax,
            invoice_number=None,
            invoice_date="30 March 2026",
            due_date="29 April 2026",
            po_number="PO-2026-001",
            currency="INR",
            items=[Item("A4 Copy Paper (80 GSM)", D("5"), D("250"), D("1250"))],
            subtotal=D("1250"),
            tax_amount=D("225"),
            total_amount=D("1475"),
            tax_rate_pct=D("18"),
        ),
        InvoiceSpec(
            filename="18_currency_mismatch.pdf",
            vendor_name=sunrise,
            vendor_tax_id=sunrise_tax,
            invoice_number="INV-SUN-2026-3010",
            invoice_date="31 March 2026",
            due_date="30 April 2026",
            po_number="PO-2026-001",
            currency="USD",
            items=[Item("A4 Copy Paper (80 GSM)", D("10"), D("25"), D("250"))],
            subtotal=D("250"),
            tax_amount=D("45"),
            total_amount=D("295"),
            tax_rate_pct=D("18"),
        ),
        InvoiceSpec(
            filename="19_vendor_name_variant.pdf",
            vendor_name="Sunrise Office Supply Pvt Ltd",
            vendor_tax_id=sunrise_tax,
            invoice_number="INV-SUN-2026-3011",
            invoice_date="1 April 2026",
            due_date="1 May 2026",
            po_number="PO-2026-001",
            currency="INR",
            items=[
                Item("A4 Copy Paper (80 GSM)", D("5"), D("250"), D("1250")),
                Item("Black Gel Pens (Pack of 10)", D("2"), D("120"), D("240")),
            ],
            subtotal=D("1490"),
            tax_amount=D("268.20"),
            total_amount=D("1758.20"),
            tax_rate_pct=D("18"),
        ),
        InvoiceSpec(
            filename="20_vendor_tax_mismatch.pdf",
            vendor_name=sunrise,
            vendor_tax_id=horizon_tax,
            invoice_number="INV-SUN-2026-3012",
            invoice_date="2 April 2026",
            due_date="2 May 2026",
            po_number="PO-2026-001",
            currency="INR",
            items=[Item("A4 Copy Paper (80 GSM)", D("5"), D("250"), D("1250"))],
            subtotal=D("1250"),
            tax_amount=D("225"),
            total_amount=D("1475"),
            tax_rate_pct=D("18"),
        ),
        InvoiceSpec(
            filename="21_multipage_invoice_horizon.pdf",
            vendor_name=horizon,
            vendor_tax_id=horizon_tax,
            invoice_number="INV-HOR-2026-2004",
            invoice_date="3 April 2026",
            due_date="3 May 2026",
            po_number="PO-2026-002",
            currency="INR",
            items=[
                Item("Industrial Bearing 6204", D("5"), D("1250"), D("6250")),
                Item("Hydraulic Hose 1/2 inch", D("5"), D("1500"), D("7500")),
            ],
            subtotal=D("13750"),
            tax_amount=D("2475"),
            total_amount=D("16225"),
            tax_rate_pct=D("18"),
            page_break_after=1,
        ),
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate LedgerFlow sample invoice PDFs.")
    parser.add_argument("--output", default="sample_data/invoices")
    args = parser.parse_args()

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    for old in output_dir.glob("*.pdf"):
        old.unlink()

    specs = sample_specs()
    for spec in specs:
        pdf = build_invoice_pdf(spec)
        if spec.scanned:
            pdf = rasterize_pdf(pdf)
        (output_dir / spec.filename).write_bytes(pdf)

    clean_path = output_dir / "01_clean_invoice_sunrise.pdf"
    duplicate_file = output_dir / "22_exact_file_duplicate.pdf"
    shutil.copyfile(clean_path, duplicate_file)

    corrupt_bytes = (
        b"%PDF-1.7\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 99 0 R >>\nendobj\n"
        b"this file is intentionally corrupted for LedgerFlow failure-path testing\n"
    )
    (output_dir / "23_corrupt_unreadable.pdf").write_bytes(corrupt_bytes)

    print(f"Generated {len(list(output_dir.glob('*.pdf')))} sample PDFs in {output_dir}")


if __name__ == "__main__":
    main()
