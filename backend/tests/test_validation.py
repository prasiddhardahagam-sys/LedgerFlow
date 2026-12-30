from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.models.enums import ExtractionSource, FindingPolicy
from app.services.extraction.types import ExtractedLineItem, FieldValue
from app.services.validation import validate_invoice


def codes(result) -> set[str]:
    return {finding.code for finding in result.findings}


def test_clean_invoice_has_no_findings(invoice_factory, settings):
    result = validate_invoice(invoice_factory(), settings, as_of=date(2026, 3, 20))
    assert result.findings == []


def test_missing_invoice_number_is_blocking(invoice_factory, settings):
    result = validate_invoice(invoice_factory(invoice_number=None), settings, as_of=date(2026, 3, 20))
    assert "MISSING_INVOICE_NUMBER" in codes(result)
    finding = next(f for f in result.findings if f.code == "MISSING_INVOICE_NUMBER")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING
    assert finding.field == "invoice_number"


def test_missing_po_reference_is_not_a_validation_error(invoice_factory, settings):
    result = validate_invoice(invoice_factory(po_number=None), settings, as_of=date(2026, 3, 20))
    assert "MISSING_PO_NUMBER" not in codes(result)
    assert result.findings == []


def test_missing_required_fields_all_reported(invoice_factory, settings):
    result = validate_invoice(
        invoice_factory(
            vendor_name=None,
            vendor_tax_id=None,
            invoice_number=None,
            invoice_date=None,
            currency=None,
            subtotal=None,
            tax_amount=None,
            total_amount=None,
            line_items=[],
        ),
        settings,
        as_of=date(2026, 3, 20),
    )
    assert codes(result) >= {
        "MISSING_VENDOR_IDENTITY",
        "MISSING_INVOICE_NUMBER",
        "MISSING_INVOICE_DATE",
        "MISSING_CURRENCY",
        "MISSING_SUBTOTAL",
        "MISSING_TAX_AMOUNT",
        "MISSING_TOTAL_AMOUNT",
        "MISSING_LINE_ITEMS",
    }
    assert all(f.policy == FindingPolicy.REVIEW_BLOCKING for f in result.findings)


def test_total_mismatch_is_not_silently_corrected(invoice_factory, settings):
    invoice = invoice_factory(
        subtotal=Decimal("21000.00"),
        tax_amount=Decimal("3780.00"),
        total_amount=Decimal("26000.00"),
    )
    result = validate_invoice(invoice, settings, as_of=date(2026, 3, 20))
    assert "INVOICE_TOTAL_MISMATCH" in codes(result)
    finding = next(f for f in result.findings if f.code == "INVOICE_TOTAL_MISMATCH")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING
    assert Decimal(finding.details["expected_total"]) == Decimal("24780.00")
    assert Decimal(finding.details["difference"]) == Decimal("1220.00")
    assert invoice.total_amount.value == Decimal("26000.00")


def test_rounding_tolerance_boundary(invoice_factory, settings):
    within = invoice_factory(total_amount=Decimal("24780.02"))
    beyond = invoice_factory(total_amount=Decimal("24780.03"))

    assert "INVOICE_TOTAL_MISMATCH" not in codes(
        validate_invoice(within, settings, as_of=date(2026, 3, 20))
    )
    assert "INVOICE_TOTAL_MISMATCH" in codes(
        validate_invoice(beyond, settings, as_of=date(2026, 3, 20))
    )


def test_line_total_mismatch(invoice_factory, settings):
    items = [
        ExtractedLineItem(
            description="A4 Copy Paper (80 GSM)",
            quantity=Decimal("60"),
            unit_price=Decimal("250"),
            total=Decimal("14000"),
            source=ExtractionSource.TEXT,
            confidence=0.9,
        ),
        ExtractedLineItem(
            description="Black Gel Pens (Pack of 10)",
            quantity=Decimal("50"),
            unit_price=Decimal("120"),
            total=Decimal("6000"),
            source=ExtractionSource.TEXT,
            confidence=0.9,
        ),
    ]
    result = validate_invoice(invoice_factory(line_items=items), settings, as_of=date(2026, 3, 20))
    assert "LINE_TOTAL_MISMATCH" in codes(result)
    finding = next(f for f in result.findings if f.code == "LINE_TOTAL_MISMATCH")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING
    assert finding.details["line_number"] == 1
    assert Decimal(finding.details["expected_total"]) == Decimal("15000")


def test_subtotal_line_sum_mismatch(invoice_factory, settings):
    invoice = invoice_factory(
        subtotal=Decimal("22000.00"),
        tax_amount=Decimal("3960.00"),
        total_amount=Decimal("25960.00"),
    )
    result = validate_invoice(invoice, settings, as_of=date(2026, 3, 20))
    assert "SUBTOTAL_LINE_SUM_MISMATCH" in codes(result)
    assert "INVOICE_TOTAL_MISMATCH" not in codes(result)


def test_incomplete_line_item(invoice_factory, settings):
    items = [
        ExtractedLineItem(
            description="A4 Copy Paper (80 GSM)",
            quantity=None,
            unit_price=Decimal("250"),
            total=Decimal("15000"),
            source=ExtractionSource.TEXT,
            confidence=0.9,
        )
    ]
    result = validate_invoice(invoice_factory(line_items=items), settings, as_of=date(2026, 3, 20))
    assert "LINE_ITEM_INCOMPLETE" in codes(result)
    finding = next(f for f in result.findings if f.code == "LINE_ITEM_INCOMPLETE")
    assert finding.details["missing"] == ["quantity"]


def test_low_extraction_confidence_is_overrideable(invoice_factory, settings):
    invoice = invoice_factory(
        total_amount=FieldValue.present(
            Decimal("24780.00"), source=ExtractionSource.OCR, confidence=0.50
        )
    )
    result = validate_invoice(invoice, settings, as_of=date(2026, 3, 20))
    finding = next(f for f in result.findings if f.code == "LOW_EXTRACTION_CONFIDENCE")
    assert finding.policy == FindingPolicy.REVIEW_OVERRIDEABLE
    assert "total_amount" in finding.details["fields"]


def test_manual_source_confidence_is_not_flagged(invoice_factory, settings):
    invoice = invoice_factory(
        total_amount=FieldValue.present(
            Decimal("24780.00"), source=ExtractionSource.MANUAL, confidence=1.0
        )
    )
    assert validate_invoice(invoice, settings, as_of=date(2026, 3, 20)).findings == []


def test_low_line_item_confidence_is_overrideable(invoice_factory, settings):
    invoice = invoice_factory(line_items_confidence=0.50)
    result = validate_invoice(invoice, settings, as_of=date(2026, 3, 20))
    finding = next(f for f in result.findings if f.code == "LOW_LINE_ITEM_CONFIDENCE")
    assert finding.policy == FindingPolicy.REVIEW_OVERRIDEABLE


def test_currency_and_date_checks(invoice_factory, settings):
    result = validate_invoice(
        invoice_factory(
            currency="XYZ",
            invoice_date=date(2026, 3, 15),
            due_date=date(2026, 3, 1),
        ),
        settings,
        as_of=date(2026, 3, 20),
    )
    assert "UNSUPPORTED_CURRENCY" in codes(result)
    assert "DUE_DATE_BEFORE_INVOICE_DATE" in codes(result)

    future = validate_invoice(
        invoice_factory(invoice_date=date(2027, 1, 1), due_date=date(2027, 2, 1)),
        settings,
        as_of=date(2026, 3, 20),
    )
    assert "INVOICE_DATE_OUT_OF_RANGE" in codes(future)


def test_invalid_invoice_number_format(invoice_factory, settings):
    result = validate_invoice(
        invoice_factory(invoice_number="###"), settings, as_of=date(2026, 3, 20)
    )
    assert "INVALID_INVOICE_NUMBER" in codes(result)
