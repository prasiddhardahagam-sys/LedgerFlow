from __future__ import annotations

import io
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from random import Random

try:
    import pymupdf as fitz
except ImportError:
    import fitz
from PIL import Image, ImageEnhance

TWO = Decimal("0.01")
AUTO = object()

INK = (0.07, 0.08, 0.10)
MUTED = (0.36, 0.39, 0.44)
LIGHT_RULE = (0.78, 0.80, 0.83)
WHITE = (1.0, 1.0, 1.0)
ACCENT_BLUE = (0.0, 0.37, 1.0)
ACCENT_TEAL = (0.02, 0.45, 0.48)
ACCENT_PLUM = (0.34, 0.16, 0.48)
ACCENT_FOREST = (0.08, 0.31, 0.20)
ACCENT_SLATE = (0.17, 0.22, 0.30)
ACCENT_RUST = (0.65, 0.22, 0.08)

MONTH_LONG = [
    "",
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
MONTH_SHORT = [
    "",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
]


def D(value: str | int | Decimal) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def q(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def qty_text(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def decimal_text(value: Decimal | None) -> str | None:
    return None if value is None else f"{q(value):.2f}"


def grouped_number(value: Decimal, *, indian: bool = False) -> str:
    value = q(value)
    sign = "-" if value < 0 else ""
    whole, fraction = f"{abs(value):.2f}".split(".")
    if indian and len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join([*groups, tail])
    elif len(whole) > 3:
        whole = f"{int(whole):,}"
    return f"{sign}{whole}.{fraction}"


def plain_money(value: Decimal, *, indian: bool = False) -> str:
    return grouped_number(value, indian=indian)


def amount_text(
    currency: str | None,
    value: Decimal,
    *,
    indian: bool = False,
) -> str:
    grouped = grouped_number(value, indian=indian)
    return f"{currency} {grouped}" if currency else grouped


def format_date(value: date | None, style: str) -> str | None:
    if value is None:
        return None
    if style == "dmy_text":
        return f"{value.day} {MONTH_LONG[value.month]} {value.year}"
    if style == "dmy_short":
        return f"{value.day} {MONTH_SHORT[value.month]} {value.year}"
    if style == "dmy_slash":
        return value.strftime("%d/%m/%Y")
    if style == "dmy_dot":
        return value.strftime("%d.%m.%Y")
    if style == "iso":
        return value.isoformat()
    if style == "mdy_short":
        return f"{MONTH_SHORT[value.month]} {value.day}, {value.year}"
    if style == "mdy_text":
        return f"{MONTH_LONG[value.month]} {value.day}, {value.year}"
    raise ValueError(f"Unsupported date style: {style}")


@dataclass(frozen=True)
class LineItem:
    description: str
    quantity: Decimal
    unit_price: Decimal
    total: Decimal | None = None

    def resolved_total(self) -> Decimal:
        return self.total if self.total is not None else q(self.quantity * self.unit_price)


@dataclass(frozen=True)
class InvoiceSpec:
    case_id: str
    filename: str
    pack: str
    subdir: str
    template: str
    vendor_name: str | None
    vendor_tax_id: str | None
    invoice_number: str | None
    invoice_date: date | None
    due_date: date | None
    po_number: str | None
    currency: str | None
    items: tuple[LineItem, ...] = field(default_factory=tuple)
    subtotal: Decimal | None = None
    tax_amount: Decimal | None = None
    total_amount: Decimal | None = None
    tax_rate_pct: Decimal | None = Decimal("18")
    tax_label: str = "GST"
    document_title: str = "TAX INVOICE"
    vendor_label: str = "Vendor"
    tax_id_label: str = "Vendor Tax ID"
    invoice_number_label: str = "Invoice Number"
    invoice_date_label: str = "Invoice Date"
    due_date_label: str = "Due Date"
    po_label: str = "Purchase Order"
    currency_label: str = "Currency"
    subtotal_label: str = "Subtotal"
    total_label: str = "Total"
    columns: tuple[str, str, str, str] | None = None
    date_format: str = "dmy_text"
    notes: tuple[str, ...] = field(default_factory=tuple)
    paper: str = "A4"
    accent: tuple[float, float, float] = ACCENT_BLUE
    indian_numbers: bool = False
    omit_table_header: bool = False
    force_page_break_after: int | None = None
    table_desc_width: float | None = None
    scan: str | None = None
    scan_dpi: int = 200
    scan_angle: float = 0.18
    scan_noise: float = 0.025
    scan_contrast: float = 0.94
    decision: str | None = "APPROVED"
    expected_findings: tuple[str, ...] = field(default_factory=tuple)
    expected_po_number: str | None = None
    tags: tuple[str, ...] = field(default_factory=tuple)
    order: int = 0
    sequence: str | None = None
    depends_on: tuple[str, ...] = field(default_factory=tuple)
    requires_clean_db: bool = True
    source_case_id: str | None = None
    error_kind: str | None = None
    expected_upload_error: str | None = None
    expected_run_status: str = "COMPLETED"
    expected_failure_stage: str | None = None
    expected_error_code: str | None = None
    owner: str = "LedgerFlow Invoice Lab"

    @property
    def line_sum(self) -> Decimal:
        return q(sum((item.resolved_total() for item in self.items), Decimal("0")))

    @property
    def effective_template(self) -> str:
        if self.scan:
            return f"{self.template}+{self.scan}_scan"
        return self.template

    @property
    def resolved_po_number(self) -> str | None:
        return self.expected_po_number if self.expected_po_number is not None else self.po_number


def metadata_entries(
    spec: InvoiceSpec,
    *,
    include_invoice_number: bool = True,
) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    if include_invoice_number and spec.invoice_number is not None:
        entries.append((spec.invoice_number_label, spec.invoice_number))
    if spec.invoice_date is not None:
        entries.append(
            (spec.invoice_date_label, format_date(spec.invoice_date, spec.date_format) or "")
        )
    if spec.due_date is not None:
        entries.append((spec.due_date_label, format_date(spec.due_date, spec.date_format) or ""))
    if spec.po_number is not None:
        entries.append((spec.po_label, spec.po_number))
    if spec.currency is not None:
        entries.append((spec.currency_label, spec.currency))
    return entries


def vendor_entries(spec: InvoiceSpec) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    if spec.vendor_name is not None:
        entries.append((spec.vendor_label, spec.vendor_name))
    if spec.vendor_tax_id is not None:
        entries.append((spec.tax_id_label, spec.vendor_tax_id))
    return entries


def summary_entries(spec: InvoiceSpec) -> list[tuple[str, str, bool]]:
    rows: list[tuple[str, str, bool]] = []
    if spec.subtotal is not None:
        rows.append(
            (
                spec.subtotal_label,
                amount_text(spec.currency, spec.subtotal, indian=spec.indian_numbers),
                False,
            )
        )
    if spec.tax_amount is not None:
        tax_label = spec.tax_label
        if spec.tax_rate_pct is not None:
            tax_label = f"{tax_label} ({qty_text(spec.tax_rate_pct)}%)"
        rows.append(
            (
                tax_label,
                amount_text(spec.currency, spec.tax_amount, indian=spec.indian_numbers),
                False,
            )
        )
    if spec.total_amount is not None:
        rows.append(
            (
                spec.total_label,
                amount_text(spec.currency, spec.total_amount, indian=spec.indian_numbers),
                True,
            )
        )
    return rows


def page_size(spec: InvoiceSpec) -> tuple[float, float]:
    if spec.paper == "Letter":
        return 612.0, 792.0
    if spec.paper == "Landscape":
        return 842.0, 595.0
    return 595.0, 842.0


def text_width(value: str, font: str, size: float) -> float:
    return float(fitz.get_text_length(value, fontname=font, fontsize=size))


def draw_text(
    page: fitz.Page,
    x: float,
    y: float,
    value: str | None,
    *,
    font: str = "helv",
    size: float = 10,
    color: tuple[float, float, float] = INK,
    align: str = "left",
) -> None:
    if value is None:
        return
    value = str(value)
    if not value:
        return
    if align != "left":
        width = text_width(value, font, size)
        if align == "right":
            x -= width
        elif align == "center":
            x -= width / 2
    page.insert_text((x, y), value, fontname=font, fontsize=size, color=color)


def draw_rect(
    page: fitz.Page,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    *,
    fill: tuple[float, float, float] | None = None,
    stroke: tuple[float, float, float] | None = None,
    width: float = 0.7,
) -> None:
    page.draw_rect(fitz.Rect(x0, y0, x1, y1), color=stroke, fill=fill, width=width)


def draw_line(
    page: fitz.Page,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    *,
    color: tuple[float, float, float] = LIGHT_RULE,
    width: float = 0.7,
) -> None:
    page.draw_line(fitz.Point(x0, y0), fitz.Point(x1, y1), color=color, width=width)


def draw_mark(
    page: fitz.Page,
    x: float,
    y: float,
    size: float,
    color: tuple[float, float, float],
    *,
    variant: int = 0,
) -> None:
    draw_rect(page, x, y, x + size, y + size, fill=color)
    inset = size * 0.22
    if variant % 3 == 0:
        draw_rect(
            page,
            x + inset,
            y + inset,
            x + size * 0.46,
            y + size - inset,
            fill=WHITE,
        )
        draw_rect(
            page,
            x + inset,
            y + size - inset - size * 0.18,
            x + size - inset,
            y + size - inset,
            fill=WHITE,
        )
    elif variant % 3 == 1:
        page.draw_circle(
            fitz.Point(x + size / 2, y + size / 2),
            size * 0.25,
            color=WHITE,
            fill=WHITE,
        )
    else:
        draw_rect(
            page,
            x + inset,
            y + inset,
            x + size - inset,
            y + size - inset,
            fill=WHITE,
        )
        draw_rect(
            page,
            x + size * 0.38,
            y + size * 0.38,
            x + size * 0.62,
            y + size * 0.62,
            fill=color,
        )


def wrap_text(value: str, font: str, size: float, max_width: float) -> list[str]:
    words = value.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if text_width(candidate, font, size) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def draw_stacked_meta(
    page: fitz.Page,
    x: float,
    y: float,
    entries: Sequence[tuple[str, str]],
    *,
    font: str = "helv",
    label_font: str | None = None,
    size: float = 9.5,
    label_size: float | None = None,
    gap: float = 16.5,
    label_color: tuple[float, float, float] = MUTED,
    value_color: tuple[float, float, float] = INK,
) -> float:
    label_font = label_font or font
    label_size = label_size or size
    for label, value in entries:
        draw_text(package := page, x, y, f"{label}:", font=label_font, size=label_size, color=label_color)
        value_width = text_width(value, font, size)
        draw_text(package, x + max(110, value_width + 82), y, value, font=font, size=size, color=value_color)
        y += gap
    return y


def draw_meta_split(
    page: fitz.Page,
    left_x: float,
    right_x: float,
    y: float,
    entries: Sequence[tuple[str, str]],
    *,
    label_font: str = "helv",
    value_font: str = "hebo",
    label_size: float = 9.5,
    value_size: float = 9.5,
    gap: float = 17.0,
    label_color: tuple[float, float, float] = MUTED,
    value_color: tuple[float, float, float] = INK,
) -> float:
    for label, value in entries:
        draw_text(page, left_x, y, f"{label}:", font=label_font, size=label_size, color=label_color)
        draw_text(
            page,
            right_x,
            y,
            value,
            font=value_font,
            size=value_size,
            color=value_color,
            align="right",
        )
        y += gap
    return y


def draw_meta_right(
    page: fitz.Page,
    right_x: float,
    y: float,
    entries: Sequence[tuple[str, str]],
    *,
    font: str = "helv",
    size: float = 9.5,
    gap: float = 16.0,
    color: tuple[float, float, float] = INK,
) -> float:
    for label, value in entries:
        draw_text(page, right_x, y, f"{label}: {value}", font=font, size=size, color=color, align="right")
        y += gap
    return y


def draw_summary(
    page: fitz.Page,
    spec: InvoiceSpec,
    x_label: float,
    x_right: float,
    y: float,
    *,
    font: str = "helv",
    label_color: tuple[float, float, float] = MUTED,
    value_color: tuple[float, float, float] = INK,
    size: float = 9.5,
    gap: float = 16.5,
    top_rule: tuple[float, float, float] | None = LIGHT_RULE,
) -> float:
    rows = summary_entries(spec)
    if not rows:
        return y
    if top_rule is not None:
        draw_line(page, x_label, y - 10, x_right, y - 10, color=top_rule, width=0.8)
    for label, value, emphasize in rows:
        label_font = "hebo" if emphasize else font
        value_font = "hebo" if emphasize else font
        row_size = size + 1.0 if emphasize else size
        draw_text(page, x_label, y, f"{label}:", font=label_font, size=row_size, color=label_color)
        draw_text(
            page,
            x_right,
            y,
            value,
            font=value_font,
            size=row_size,
            color=value_color,
            align="right",
        )
        y += gap + (2 if emphasize else 0)
    return y


def draw_notes(
    page: fitz.Page,
    spec: InvoiceSpec,
    x: float,
    y: float,
    max_width: float,
    *,
    font: str = "helv",
    size: float = 8.5,
    color: tuple[float, float, float] = MUTED,
    gap: float = 11.5,
) -> float:
    for note in spec.notes:
        for line in wrap_text(note, font, size, max_width):
            draw_text(page, x, y, line, font=font, size=size, color=color)
            y += gap
        y += 2
    return y


def new_page(doc: fitz.Document, spec: InvoiceSpec, *, fill: tuple[float, float, float] | None = None) -> fitz.Page:
    width, height = page_size(spec)
    page = doc.new_page(width=width, height=height)
    if fill is not None:
        draw_rect(page, 0, 0, width, height, fill=fill)
    return page


def columns_for(
    labels: tuple[str, str, str, str],
    content_width: float,
    desc_width: float | None = None,
) -> list[tuple[str, str, float, str]]:
    qty_w = 46.0
    price_w = 82.0
    amount_w = 92.0
    desc_w = desc_width if desc_width is not None else max(150.0, content_width - qty_w - price_w - amount_w)
    return [
        ("desc", labels[0], desc_w, "left"),
        ("qty", labels[1], qty_w, "right"),
        ("price", labels[2], price_w, "right"),
        ("amount", labels[3], amount_w, "right"),
    ]


def draw_table(
    doc: fitz.Document,
    spec: InvoiceSpec,
    page: fitz.Page,
    y: float,
    labels: tuple[str, str, str, str],
    *,
    x0: float,
    x1: float,
    font: str = "helv",
    font_size: float = 9.5,
    header_font: str | None = None,
    header_size: float = 8.0,
    row_padding: float = 4.2,
    line_height: float = 12.0,
    min_row_height: float = 19.0,
    header_fill: tuple[float, float, float] | None = None,
    header_color: tuple[float, float, float] = INK,
    grid_color: tuple[float, float, float] | None = None,
    zebra: tuple[float, float, float] | None = None,
    show_header: bool = True,
    force_break_after: int | None = None,
    continuation: Callable[[], tuple[fitz.Page, float]] | None = None,
    bottom_margin: float = 58.0,
    desc_width: float | None = None,
) -> tuple[fitz.Page, float]:
    header_font = header_font or font
    columns = columns_for(labels, x1 - x0, desc_width=desc_width)
    pad = 4.0

    def draw_header(target_page: fitz.Page, top: float) -> float:
        if not show_header:
            return top
        header_h = header_size + 9.0
        if header_fill is not None:
            draw_rect(target_page, x0, top, x1, top + header_h, fill=header_fill)
        baseline = top + header_size + 3.5
        cursor = x0
        for key, label, width, align in columns:
            if key == "desc":
                draw_text(
                    target_page,
                    cursor + pad,
                    baseline,
                    label,
                    font=header_font,
                    size=header_size,
                    color=header_color,
                )
            elif align == "right":
                draw_text(
                    target_page,
                    cursor + width - pad,
                    baseline,
                    label,
                    font=header_font,
                    size=header_size,
                    color=header_color,
                    align="right",
                )
            else:
                draw_text(
                    target_page,
                    cursor + width / 2,
                    baseline,
                    label,
                    font=header_font,
                    size=header_size,
                    color=header_color,
                    align="center",
                )
            cursor += width
        if grid_color is not None:
            draw_line(target_page, x0, top + header_h, x1, top + header_h, color=grid_color, width=0.7)
        return top + header_h + 2.0

    if continuation is None:
        raise ValueError("draw_table requires a continuation callback")
    y = draw_header(page, y)
    bottom_limit = page.rect.height - bottom_margin

    def break_page(current_page: fitz.Page, top: float) -> tuple[fitz.Page, float]:
        new_p, new_y = continuation()
        new_y = draw_header(new_p, new_y)
        return new_p, new_y

    for index, item in enumerate(spec.items if spec.items else ()):
        if force_break_after is not None and index == force_break_after:
            page, y = break_page(page, y)
        desc_width = columns[0][2] - pad * 2
        desc_lines = wrap_text(item.description, font, font_size, desc_width)
        row_height = max(min_row_height, row_padding * 2 + len(desc_lines) * line_height)
        if y + row_height > bottom_limit:
            page, y = break_page(page, y)

        if zebra is not None and index % 2 == 1:
            draw_rect(page, x0, y, x1, y + row_height, fill=zebra)

        cursor = x0
        baseline = y + row_padding + font_size * 0.95
        for line_index, line in enumerate(desc_lines):
            draw_text(page, cursor + pad, baseline + line_index * line_height, line, font=font, size=font_size)
        cursor += columns[0][2]
        qty_display = f"{item.quantity:.2f}" if spec.scan else qty_text(item.quantity)
        draw_text(
            page,
            cursor + columns[1][2] - pad,
            baseline,
            qty_display,
            font=font,
            size=font_size,
            align="right",
        )
        cursor += columns[1][2]
        draw_text(
            page,
            cursor + columns[2][2] - pad,
            baseline,
            plain_money(item.unit_price, indian=spec.indian_numbers),
            font=font,
            size=font_size,
            align="right",
        )
        cursor += columns[2][2]
        draw_text(
            page,
            cursor + columns[3][2] - pad,
            baseline,
            plain_money(item.resolved_total(), indian=spec.indian_numbers),
            font=font,
            size=font_size,
            align="right",
        )

        if grid_color is not None:
            draw_line(page, x0, y + row_height, x1, y + row_height, color=grid_color, width=0.55)
            cursor = x0
            for _, _, width, _ in columns[:-1]:
                cursor += width
                draw_line(page, cursor, y, cursor, y + row_height, color=grid_color, width=0.5)
        y += row_height
    return page, y


def render_classic_grid(doc: fitz.Document, spec: InvoiceSpec) -> None:
    page = new_page(doc, spec)
    width, height = page.rect.width, page.rect.height
    margin = 42.0
    draw_rect(page, margin, 26, width - margin, 30, fill=spec.accent)
    draw_mark(page, margin, 42, 22, spec.accent, variant=0)
    y_left = 66.0
    if spec.vendor_name is not None:
        draw_text(page, margin + 33, y_left, f"{spec.vendor_label}: {spec.vendor_name}", font="hebo", size=11)
    if spec.vendor_tax_id is not None:
        draw_text(
            page,
            margin + 33,
            y_left + 16,
            f"{spec.tax_id_label}: {spec.vendor_tax_id}",
            font="helv",
            size=9,
            color=MUTED,
        )
    draw_text(page, width - margin, 46, spec.document_title.upper(), font="hebo", size=18, align="right")
    meta_bottom = draw_meta_right(page, width - margin, 110, metadata_entries(spec), font="helv", size=9.5, gap=16)
    table_y = max(190.0, meta_bottom + 14)
    labels = spec.columns or ("Description", "Qty", "Unit Price", "Amount")

    def continuation() -> tuple[fitz.Page, float]:
        new_p = new_page(doc, spec)
        draw_text(new_p, margin, 58, f"{spec.document_title.upper()} - CONTINUATION", font="hebo", size=14)
        return new_p, 92.0

    page, y = draw_table(
        doc,
        spec,
        page,
        table_y,
        labels,
        x0=margin,
        x1=width - margin,
        header_fill=(0.94, 0.95, 0.97),
        grid_color=LIGHT_RULE,
        show_header=not spec.omit_table_header,
        continuation=continuation,
        desc_width=spec.table_desc_width,
    )
    y += 24
    y = draw_summary(page, spec, width - margin - 230, width - margin, max(y, 160), top_rule=LIGHT_RULE)
    draw_notes(page, spec, margin, max(y + 14, height - 95), width - margin * 2 - 250, font="helv", size=8.5)


def render_modern_minimal(doc: fitz.Document, spec: InvoiceSpec) -> None:
    page = new_page(doc, spec)
    width, height = page.rect.width, page.rect.height
    margin = 46.0
    draw_rect(page, 0, 0, width, 12, fill=spec.accent)
    draw_mark(page, margin, 36, 26, spec.accent, variant=1)
    draw_text(page, margin, 86, spec.document_title.upper(), font="hebo", size=24)
    y = 112.0
    if spec.vendor_name is not None:
        draw_text(page, margin, y, f"{spec.vendor_label}: {spec.vendor_name}", font="hebo", size=11)
        y += 17
    if spec.vendor_tax_id is not None:
        draw_text(page, margin, y, f"{spec.tax_id_label}: {spec.vendor_tax_id}", font="helv", size=9.5, color=MUTED)
        y += 15
    y += 14
    y = draw_meta_split(
        page,
        margin,
        width - margin,
        y,
        metadata_entries(spec),
        label_font="helv",
        value_font="hebo",
        label_size=9.0,
        value_size=9.5,
        gap=17.0,
    )
    table_y = max(y + 16, 235.0)
    labels = spec.columns or ("Item", "Qty", "Rate", "Total")

    def continuation() -> tuple[fitz.Page, float]:
        new_p = new_page(doc, spec)
        draw_rect(new_p, 0, 0, width, 8, fill=spec.accent)
        draw_text(new_p, margin, 58, f"{spec.document_title.upper()} - CONTINUATION", font="hebo", size=13)
        return new_p, 92.0

    page, table_bottom = draw_table(
        doc,
        spec,
        page,
        table_y,
        labels,
        x0=margin,
        x1=width - margin,
        font_size=9.3,
        header_fill=None,
        header_color=MUTED,
        grid_color=None,
        zebra=(0.97, 0.975, 0.985),
        show_header=not spec.omit_table_header,
        continuation=continuation,
        desc_width=spec.table_desc_width,
        bottom_margin=64,
    )
    draw_line(page, margin, table_bottom + 5, width - margin, table_bottom + 5, color=LIGHT_RULE, width=0.7)
    y_summary = draw_summary(
        page,
        spec,
        width - margin - 230,
        width - margin,
        table_bottom + 26,
        top_rule=None,
        size=9.5,
        gap=16.5,
    )
    draw_notes(
        page,
        spec,
        margin,
        max(y_summary + 18, height - 74),
        width - margin * 2 - 250,
        font="helv",
        size=8.5,
    )


def render_split_blocks(doc: fitz.Document, spec: InvoiceSpec) -> None:
    page = new_page(doc, spec)
    width, height = page.rect.width, page.rect.height
    margin = 46.0
    draw_rect(page, margin, 26, width - margin, 28.5, fill=spec.accent)
    draw_text(page, width / 2, 58, spec.document_title.upper(), font="hebo", size=20, align="center")
    left_y = 114.0
    if spec.vendor_name is not None:
        draw_text(page, margin, left_y, f"{spec.vendor_label}: {spec.vendor_name}", font="hebo", size=10.5)
        left_y += 17
    if spec.vendor_tax_id is not None:
        draw_text(
            page,
            margin,
            left_y,
            f"{spec.tax_id_label}: {spec.vendor_tax_id}",
            font="helv",
            size=9.5,
            color=MUTED,
        )
        left_y += 15
    right_entries = metadata_entries(spec)
    meta_bottom = draw_meta_right(page, width - margin, 164, right_entries, font="helv", size=9.5, gap=17)
    table_y = max(232.0, meta_bottom + 16)
    labels = spec.columns or ("Description", "Qty", "Unit Price", "Amount")

    def continuation() -> tuple[fitz.Page, float]:
        new_p = new_page(doc, spec)
        draw_text(new_p, width / 2, 56, f"{spec.document_title.upper()} - CONTINUATION", font="hebo", size=14, align="center")
        return new_p, 92.0

    page, table_bottom = draw_table(
        doc,
        spec,
        page,
        table_y,
        labels,
        x0=margin,
        x1=width - margin,
        font="helv",
        font_size=9.4,
        header_fill=None,
        header_color=MUTED,
        grid_color=(0.86, 0.87, 0.89),
        show_header=not spec.omit_table_header,
        continuation=continuation,
        desc_width=spec.table_desc_width,
        bottom_margin=64,
    )
    y_summary = draw_summary(
        page,
        spec,
        width - margin - 220,
        width - margin,
        table_bottom + 24,
        top_rule=LIGHT_RULE,
    )
    draw_notes(page, spec, margin, max(y_summary + 20, height - 74), width - margin * 2 - 240, size=8.5)


def render_dense_retail(doc: fitz.Document, spec: InvoiceSpec) -> None:
    page = new_page(doc, spec)
    width, height = page.rect.width, page.rect.height
    margin = 38.0
    draw_rect(page, 0, 0, width, 66, fill=spec.accent)
    draw_mark(page, margin, 20, 26, WHITE, variant=2)
    draw_text(page, margin + 36, 42, spec.document_title.upper(), font="hebo", size=17, color=WHITE)
    draw_text(page, width - margin, 42, "RETAIL COPY", font="helv", size=8.5, color=WHITE, align="right")
    y = 94.0
    if spec.vendor_name is not None:
        draw_text(page, margin, y, f"{spec.vendor_label}: {spec.vendor_name}", font="hebo", size=10.5)
        y += 15
    if spec.vendor_tax_id is not None:
        draw_text(page, margin, y, f"{spec.tax_id_label}: {spec.vendor_tax_id}", font="helv", size=9, color=MUTED)
        y += 14
    y += 8
    y = draw_meta_split(
        page,
        margin,
        width - margin,
        y,
        metadata_entries(spec),
        label_font="helv",
        value_font="helv",
        label_size=8.6,
        value_size=9.2,
        gap=14.5,
    )
    table_y = max(y + 10, 190.0)
    labels = spec.columns or ("Item", "Qty", "Rate", "Total")

    def continuation() -> tuple[fitz.Page, float]:
        new_p = new_page(doc, spec)
        draw_rect(new_p, 0, 0, width, 28, fill=spec.accent)
        draw_text(new_p, margin, 48, f"{spec.document_title.upper()} - CONTINUATION", font="hebo", size=12)
        return new_p, 78.0

    page, table_bottom = draw_table(
        doc,
        spec,
        page,
        table_y,
        labels,
        x0=margin,
        x1=width - margin,
        font_size=8.7,
        header_font="hebo",
        header_size=7.8,
        row_padding=3.2,
        line_height=11.0,
        min_row_height=16.5,
        header_fill=(0.90, 0.92, 0.95),
        grid_color=(0.82, 0.84, 0.87),
        zebra=(0.965, 0.97, 0.98),
        show_header=not spec.omit_table_header,
        continuation=continuation,
        desc_width=spec.table_desc_width,
        bottom_margin=58,
    )
    y_summary = draw_summary(
        page,
        spec,
        width - margin - 210,
        width - margin,
        table_bottom + 20,
        top_rule=LIGHT_RULE,
        size=8.8,
        gap=14.5,
    )
    draw_notes(page, spec, margin, max(y_summary + 14, height - 68), width - margin * 2 - 230, size=8.0)


def render_service_invoice(doc: fitz.Document, spec: InvoiceSpec) -> None:
    page = new_page(doc, spec)
    width, height = page.rect.width, page.rect.height
    margin = 46.0
    draw_rect(page, 0, 0, 8, height, fill=spec.accent)
    draw_mark(page, margin, 38, 28, spec.accent, variant=0)
    draw_text(page, margin + 40, 62, spec.document_title.upper(), font="hebo", size=21)
    y = 106.0
    if spec.vendor_name is not None:
        draw_text(page, margin, y, f"{spec.vendor_label}: {spec.vendor_name}", font="hebo", size=11)
        y += 17
    if spec.vendor_tax_id is not None:
        draw_text(page, margin, y, f"{spec.tax_id_label}: {spec.vendor_tax_id}", font="helv", size=9.5, color=MUTED)
        y += 16
    y += 16
    y = draw_meta_split(
        page,
        margin,
        width - margin,
        y,
        metadata_entries(spec),
        label_font="helv",
        value_font="hebo",
        label_size=9.0,
        value_size=9.5,
        gap=17,
    )
    table_y = max(y + 18, 250.0)
    labels = spec.columns or ("Service", "Units", "Rate", "Amount")

    def continuation() -> tuple[fitz.Page, float]:
        new_p = new_page(doc, spec)
        draw_rect(new_p, 0, 0, 8, new_p.rect.height, fill=spec.accent)
        draw_text(new_p, margin, 58, f"{spec.document_title.upper()} - CONTINUATION", font="hebo", size=13)
        return new_p, 92.0

    page, table_bottom = draw_table(
        doc,
        spec,
        page,
        table_y,
        labels,
        x0=margin,
        x1=width - margin,
        font_size=9.6,
        header_fill=(0.94, 0.95, 0.97),
        grid_color=LIGHT_RULE,
        show_header=not spec.omit_table_header,
        continuation=continuation,
        desc_width=spec.table_desc_width,
        bottom_margin=66,
    )
    y_summary = draw_summary(
        page,
        spec,
        width - margin - 230,
        width - margin,
        table_bottom + 26,
        top_rule=LIGHT_RULE,
    )
    page_height = page.rect.height
    draw_notes(page, spec, margin, max(y_summary + 18, page_height - 90), width - margin * 2 - 250, size=8.5)


def render_multipage(doc: fitz.Document, spec: InvoiceSpec) -> None:
    page = new_page(doc, spec)
    width = page.rect.width
    margin = 42.0
    draw_rect(page, margin, 26, width - margin, 30, fill=spec.accent)
    draw_mark(page, margin, 42, 22, spec.accent, variant=0)
    y_left = 66.0
    if spec.vendor_name is not None:
        draw_text(page, margin + 33, y_left, f"{spec.vendor_label}: {spec.vendor_name}", font="hebo", size=11)
    if spec.vendor_tax_id is not None:
        draw_text(
            page,
            margin + 33,
            y_left + 16,
            f"{spec.tax_id_label}: {spec.vendor_tax_id}",
            font="helv",
            size=9,
            color=MUTED,
        )
    draw_text(page, width - margin, 46, spec.document_title.upper(), font="hebo", size=18, align="right")
    meta_bottom = draw_meta_right(page, width - margin, 110, metadata_entries(spec), font="helv", size=9.5, gap=16)
    labels = spec.columns or ("Description", "Qty", "Unit Price", "Amount")

    def continuation() -> tuple[fitz.Page, float]:
        new_p = new_page(doc, spec)
        draw_rect(new_p, margin, 26, width - margin, 29, fill=spec.accent)
        draw_text(new_p, margin, 60, f"{spec.document_title.upper()} - CONTINUATION", font="hebo", size=14)
        draw_text(new_p, margin, 78, f"{spec.vendor_label}: {spec.vendor_name or ''}", font="helv", size=9, color=MUTED)
        return new_p, 104.0

    page, table_bottom = draw_table(
        doc,
        spec,
        page,
        max(190.0, meta_bottom + 14),
        labels,
        x0=margin,
        x1=width - margin,
        header_fill=(0.94, 0.95, 0.97),
        grid_color=LIGHT_RULE,
        show_header=not spec.omit_table_header,
        continuation=continuation,
        force_break_after=spec.force_page_break_after,
        desc_width=spec.table_desc_width,
        bottom_margin=60,
    )
    y_summary = draw_summary(
        page,
        spec,
        width - margin - 230,
        width - margin,
        table_bottom + 22,
        top_rule=LIGHT_RULE,
    )
    draw_notes(page, spec, margin, max(y_summary + 16, page.rect.height - 76), width - margin * 2 - 250, size=8.5)


def render_legacy_mono(doc: fitz.Document, spec: InvoiceSpec) -> None:
    page = new_page(doc, spec)
    width = page.rect.width
    margin = 42.0
    font = "cour"
    bold = "cobo"
    draw_text(page, width / 2, 52, spec.document_title.upper(), font=bold, size=18, align="center")
    draw_text(page, margin, 76, "=" * 78, font=font, size=8, color=MUTED)
    y = 94.0
    if spec.vendor_name is not None:
        draw_text(page, margin, y, f"{spec.vendor_label.upper()}: {spec.vendor_name}", font=bold, size=10)
        y += 15
    if spec.vendor_tax_id is not None:
        draw_text(page, margin, y, f"{spec.tax_id_label.upper()}: {spec.vendor_tax_id}", font=font, size=9.5)
        y += 14
    y += 4
    for label, value in metadata_entries(spec):
        draw_text(page, margin, y, f"{label.upper()}: {value}", font=font, size=9.5)
        y += 14
    draw_text(page, margin, y, "-" * 78, font=font, size=8, color=MUTED)
    y += 16
    labels = spec.columns or ("Particulars", "Quantity", "Rate", "Amount")

    def continuation() -> tuple[fitz.Page, float]:
        new_p = new_page(doc, spec)
        draw_text(new_p, width / 2, 52, f"{spec.document_title.upper()} - CONTINUATION", font=bold, size=13, align="center")
        return new_p, 82.0

    page, table_bottom = draw_table(
        doc,
        spec,
        page,
        y,
        labels,
        x0=margin,
        x1=width - margin,
        font=font,
        font_size=9.2,
        header_font=bold,
        header_size=8.2,
        grid_color=(0.78, 0.80, 0.82),
        zebra=None,
        show_header=not spec.omit_table_header,
        continuation=continuation,
        desc_width=spec.table_desc_width,
        bottom_margin=64,
    )
    draw_text(page, margin, table_bottom + 14, "-" * 78, font=font, size=8, color=MUTED)
    y_summary = draw_summary(
        page,
        spec,
        width - margin - 230,
        width - margin,
        table_bottom + 34,
        font=font,
        size=9.2,
        gap=15,
        top_rule=None,
    )
    draw_notes(page, spec, margin, max(y_summary + 16, page.rect.height - 76), width - margin * 2 - 250, font=font, size=8.0)


def render_utility_bill(doc: fitz.Document, spec: InvoiceSpec) -> None:
    page = new_page(doc, spec)
    width, height = page.rect.width, page.rect.height
    margin = 42.0
    draw_rect(page, 0, 0, width, 74, fill=spec.accent)
    draw_mark(page, margin, 22, 28, WHITE, variant=1)
    draw_text(page, margin + 40, 45, spec.document_title.upper(), font="hebo", size=19, color=WHITE)
    draw_text(page, width - margin, 45, "CUSTOMER BILL", font="helv", size=8.5, color=WHITE, align="right")
    y = 104.0
    if spec.vendor_name is not None:
        draw_text(page, margin, y, f"{spec.vendor_label}: {spec.vendor_name}", font="hebo", size=10.8)
        y += 16
    if spec.vendor_tax_id is not None:
        draw_text(page, margin, y, f"{spec.tax_id_label}: {spec.vendor_tax_id}", font="helv", size=9.2, color=MUTED)
        y += 14
    y += 14
    y = draw_meta_split(
        page,
        margin,
        width - margin,
        y,
        metadata_entries(spec),
        label_font="helv",
        value_font="hebo",
        label_size=9.0,
        value_size=9.4,
        gap=16.5,
    )
    table_y = max(y + 18, 232.0)
    labels = spec.columns or ("Service", "Units", "Rate", "Amount")

    def continuation() -> tuple[fitz.Page, float]:
        new_p = new_page(doc, spec)
        draw_rect(new_p, 0, 0, width, 30, fill=spec.accent)
        draw_text(new_p, margin, 54, f"{spec.document_title.upper()} - CONTINUATION", font="hebo", size=13)
        return new_p, 88.0

    page, table_bottom = draw_table(
        doc,
        spec,
        page,
        table_y,
        labels,
        x0=margin,
        x1=width - margin,
        font_size=9.4,
        header_fill=(0.92, 0.95, 0.97),
        grid_color=LIGHT_RULE,
        show_header=not spec.omit_table_header,
        continuation=continuation,
        desc_width=spec.table_desc_width,
        bottom_margin=64,
    )
    y_summary = draw_summary(
        page,
        spec,
        width - margin - 230,
        width - margin,
        table_bottom + 24,
        top_rule=LIGHT_RULE,
    )
    draw_notes(page, spec, margin, max(y_summary + 16, height - 80), width - margin * 2 - 250, size=8.2)


TEMPLATES: dict[str, Callable[[fitz.Document, InvoiceSpec], None]] = {
    "classic_grid": render_classic_grid,
    "modern_minimal": render_modern_minimal,
    "split_blocks": render_split_blocks,
    "dense_retail": render_dense_retail,
    "service_invoice": render_service_invoice,
    "multipage": render_multipage,
    "legacy_mono": render_legacy_mono,
    "utility_bill": render_utility_bill,
}


def render_invoice_pdf(spec: InvoiceSpec) -> bytes:
    doc = fitz.open()
    TEMPLATES[spec.template](doc, spec)
    doc.set_metadata(
        {
            "title": spec.document_title,
            "author": spec.vendor_name or spec.owner,
            "subject": spec.invoice_number or spec.case_id,
            "creator": spec.owner,
            "producer": spec.owner,
        }
    )
    data = doc.tobytes(garbage=4, deflate=True, no_new_id=True)
    doc.close()
    return data


def apply_scan(
    pdf_bytes: bytes,
    *,
    mode: str,
    dpi: int = 200,
    angle: float = 0.18,
    noise: float = 0.025,
    contrast: float = 0.94,
    seed: int = 1,
) -> bytes:
    source = fitz.open(stream=pdf_bytes, filetype="pdf")
    output = fitz.open()
    try:
        for page in source:
            pixmap = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False)
            image = Image.open(io.BytesIO(pixmap.tobytes("png"))).convert("L")
            if mode == "degraded":
                if contrast != 1.0:
                    image = ImageEnhance.Contrast(image).enhance(contrast)
                if angle:
                    image = image.rotate(
                        angle,
                        resample=Image.Resampling.BICUBIC,
                        expand=True,
                        fillcolor=255,
                    )
                if noise > 0:
                    rng = Random(seed)
                    grain = Image.frombytes("L", image.size, rng.randbytes(image.width * image.height))
                    image = Image.blend(image, grain, min(noise, 0.08))
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=88 if mode == "clean" else 82, optimize=True)
            new_page = output.new_page(width=page.rect.width, height=page.rect.height)
            new_page.insert_image(new_page.rect, stream=buffer.getvalue())
        data = output.tobytes(garbage=4, deflate=True, no_new_id=True)
    finally:
        source.close()
        output.close()
    return data


def build_error_bytes(kind: str, spec: InvoiceSpec) -> bytes:
    if kind == "not_pdf":
        return b"This is a plain text file, not a PDF invoice.\n"
    if kind == "empty_pdf":
        return b""
    if kind == "corrupt_pdf":
        return (
            b"%PDF-1.7\n"
            b"1 0 obj\n<< /Type /Catalog /Pages 99 0 R >>\nendobj\n"
            b"this file is intentionally corrupted for LedgerFlow failure-path testing\n"
        )
    if kind == "too_many_pages":
        doc = fitz.open()
        for index in range(11):
            page = doc.new_page(width=595, height=842)
            draw_text(page, 50, 70, f"Oversized invoice fixture - page {index + 1} of 11", font="helv", size=11)
        doc.set_metadata({"title": "Oversized page-count fixture", "creator": spec.owner, "producer": spec.owner})
        data = doc.tobytes(garbage=4, deflate=True, no_new_id=True)
        doc.close()
        return data
    if kind == "encrypted_pdf":
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        draw_text(page, 50, 70, "Encrypted invoice fixture", font="helv", size=12)
        draw_text(page, 50, 92, "Invoice Number: LFD-ENC-0001", font="helv", size=10)
        data = doc.tobytes(
            encryption=fitz.PDF_ENCRYPT_AES_256,
            owner_pw="ledgerflow-owner",
            user_pw="ledgerflow-user",
            garbage=4,
            deflate=True,
            no_new_id=True,
        )
        doc.close()
        return data
    if kind == "oversized_pdf":
        header = b"%PDF-1.7\n"
        footer = b"\n%%EOF\n"
        target = 10 * 1024 * 1024 + 131072
        filler = b"%" + b"A" * (target - len(header) - len(footer) - 1)
        return header + filler + footer
    raise ValueError(f"Unsupported error kind: {kind}")
