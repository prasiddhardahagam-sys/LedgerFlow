from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.models.enums import ExtractionSource
from app.services.extraction.parser import TABLE_TEXT_CONFIDENCE, parse_invoice
from app.services.extraction.pdf import (
    PageContent,
    TextLine,
    TextWord,
    _visual_rows_from_lines,
)


def _block_line(
    y: float,
    tokens: list[tuple[str, float, float]],
    *,
    height: float = 9.8,
    source: ExtractionSource = ExtractionSource.TEXT,
) -> TextLine:
    words = [
        TextWord(text, x0, y, x0 + width, y + height)
        for text, x0, width in tokens
    ]
    return TextLine(
        text=" ".join(text for text, _, _ in tokens),
        words=words,
        y0=y,
        x0=min(x0 for _, x0, _ in tokens),
        source=source,
    )


def _superstore_page() -> PageContent:
    block_lines = [
        _block_line(26.6, [("SuperStore", 48.0, 52.5)]),
        _block_line(27.8, [("INVOICE", 461.2, 114.0)], height=27.7),
        _block_line(58.8, [("#", 528.8, 6.0), ("10963", 539.0, 33.0)]),
        _block_line(110.6, [("Date:", 439.5, 22.9)]),
        _block_line(110.6, [("Mar 07 2013", 513.0, 54.6)]),
        _block_line(214.1, [("Item", 44.2, 18.9)]),
        _block_line(214.1, [("Quantity", 372.8, 36.2)]),
        _block_line(214.1, [("Rate", 472.5, 20.5)]),
        _block_line(214.1, [("Amount", 534.0, 33.5)]),
        _block_line(239.6, [("Hewlett Fax Machine, Color", 44.2, 126.7)]),
        _block_line(239.6, [("4", 372.8, 5.3)]),
        _block_line(239.6, [("$1,285.44", 449.2, 43.3)]),
        _block_line(239.6, [("$5,141.76", 524.2, 43.3)]),
        _block_line(255.4, [("Copiers, Technology, TEC-CO-4575", 44.2, 157.0)]),
        _block_line(319.1, [("Subtotal:", 423.8, 38.6)]),
        _block_line(319.1, [("$5,141.76", 524.2, 43.3)]),
        _block_line(340.9, [("Shipping:", 421.5, 40.9)]),
        _block_line(340.9, [("$196.32", 532.5, 35.2)]),
        _block_line(362.6, [("Total:", 438.0, 24.4)]),
        _block_line(362.6, [("$5,338.08", 524.2, 43.3)]),
    ]
    rows = _visual_rows_from_lines(block_lines, ExtractionSource.TEXT)
    return PageContent(
        page_number=1,
        width=612.0,
        height=792.0,
        source=ExtractionSource.TEXT,
        text="\n".join(line.text for line in block_lines),
        lines=block_lines,
        rows=rows,
    )


def test_visual_rows_join_separate_blocks_on_the_same_line():
    page = _superstore_page()
    row_texts = [row.text for row in page.rows]

    assert "Date: Mar 07 2013" in row_texts
    assert "Item Quantity Rate Amount" in row_texts
    assert "Hewlett Fax Machine, Color 4 $1,285.44 $5,141.76" in row_texts
    assert "Subtotal: $5,141.76" in row_texts
    assert "Total: $5,338.08" in row_texts


def test_parse_invoice_with_split_label_value_blocks_and_right_aligned_table():
    invoice = parse_invoice([_superstore_page()])

    assert invoice.vendor_name.value == "SuperStore"
    assert invoice.vendor_name.confidence == 0.65
    assert invoice.vendor_tax_id.value is None
    assert invoice.invoice_number.value == "10963"
    assert invoice.invoice_date.value == date(2013, 3, 7)
    assert invoice.due_date.value is None
    assert invoice.po_number.value is None
    assert invoice.currency.value == "USD"
    assert invoice.subtotal.value == Decimal("5141.76")
    assert invoice.tax_amount.value is None
    assert invoice.total_amount.value == Decimal("5338.08")

    assert len(invoice.line_items) == 1
    item = invoice.line_items[0]
    assert item.description == "Hewlett Fax Machine, Color Copiers, Technology, TEC-CO-4575"
    assert item.quantity == Decimal("4")
    assert item.unit_price == Decimal("1285.44")
    assert item.total == Decimal("5141.76")
    assert item.confidence == TABLE_TEXT_CONFIDENCE
    assert "Date: Mar 07 2013" in invoice.raw_text
    assert "Subtotal: $5,141.76" in invoice.raw_text
