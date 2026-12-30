from __future__ import annotations

import pytest

from app.core.exceptions import ExtractionError
from app.models.enums import ExtractionSource
from app.services.extraction import (
    ExtractedInvoice,
    FieldValue,
    LLMExtractionError,
    extract_invoice,
    merge_extractions,
)


def test_extract_text_pdf_fields(sample_dir, settings):
    data = (sample_dir / "01_clean_invoice_sunrise.pdf").read_bytes()
    invoice = extract_invoice(data, settings)

    assert invoice.method == "text"
    assert invoice.ocr_used is False
    assert invoice.page_count == 1
    assert invoice.vendor_name.value == "Sunrise Office Supplies Pvt Ltd"
    assert invoice.vendor_tax_id.value == "27AABCS1234F1Z5"
    assert invoice.invoice_number.value == "INV-SUN-2026-1001"
    assert str(invoice.invoice_date.value) == "2026-03-15"
    assert str(invoice.due_date.value) == "2026-04-14"
    assert invoice.po_number.value == "PO-2026-001"
    assert invoice.currency.value == "INR"
    assert str(invoice.subtotal.value) == "21000.00"
    assert str(invoice.tax_amount.value) == "3780.00"
    assert str(invoice.total_amount.value) == "24780.00"
    assert [(i.description, str(i.quantity), str(i.unit_price), str(i.total)) for i in invoice.line_items] == [
        ("A4 Copy Paper (80 GSM)", "60", "250.00", "15000.00"),
        ("Black Gel Pens (Pack of 10)", "50", "120.00", "6000.00"),
    ]
    assert invoice.vendor_tax_id.source == ExtractionSource.TEXT
    assert invoice.vendor_tax_id.confidence >= 0.75
    assert invoice.warnings == []


def test_extract_scanned_pdf_uses_ocr(sample_dir, settings):
    data = (sample_dir / "03_scanned_clean_invoice_horizon.pdf").read_bytes()
    invoice = extract_invoice(data, settings)

    assert invoice.method == "ocr"
    assert invoice.ocr_used is True
    assert invoice.ocr_pages == [1]
    assert invoice.vendor_name.value == "Horizon Industrial Components Ltd"
    assert invoice.vendor_tax_id.value == "27AABCH5678K1Z2"
    assert invoice.invoice_number.value == "INV-HOR-2026-2002"
    assert invoice.po_number.value == "PO-2026-002"
    assert str(invoice.total_amount.value) == "16225.00"
    assert len(invoice.line_items) == 2
    assert all(item.source == ExtractionSource.OCR for item in invoice.line_items)
    assert invoice.vendor_name.confidence >= 0.75
    assert invoice.line_items_confidence >= 0.75


def test_extract_multipage_invoice(sample_dir, settings):
    data = (sample_dir / "21_multipage_invoice_horizon.pdf").read_bytes()
    invoice = extract_invoice(data, settings)

    assert invoice.page_count == 2
    assert invoice.invoice_number.value == "INV-HOR-2026-2004"
    assert [item.description for item in invoice.line_items] == [
        "Industrial Bearing 6204",
        "Hydraulic Hose 1/2 inch",
    ]
    assert str(invoice.total_amount.value) == "16225.00"


def test_extract_corrupt_pdf_raises(sample_dir, settings):
    data = (sample_dir / "23_corrupt_unreadable.pdf").read_bytes()
    with pytest.raises(ExtractionError):
        extract_invoice(data, settings)


class _FailingExtractor:
    def __init__(self):
        self.calls = 0

    def extract(self, raw_text: str) -> ExtractedInvoice:
        self.calls += 1
        raise LLMExtractionError("malformed JSON")


def test_llm_malformed_response_falls_back_to_deterministic(sample_dir, settings):
    llm_settings = settings.model_copy(
        update={
            "extraction_llm_provider": "gemini",
            "gemini_api_key": "test-key",
            "llm_confidence": 0.8,
        }
    )
    extractor = _FailingExtractor()
    data = (sample_dir / "01_clean_invoice_sunrise.pdf").read_bytes()
    invoice = extract_invoice(data, llm_settings, llm_extractor=extractor)

    assert extractor.calls == 2
    assert invoice.method == "text"
    assert invoice.llm_used is False
    assert invoice.invoice_number.value == "INV-SUN-2026-1001"
    assert any("Optional LLM extraction failed" in warning for warning in invoice.warnings)


def test_merge_extractions_keeps_deterministic_values_and_fills_gaps(invoice_factory):
    deterministic = invoice_factory(
        due_date=None,
        po_number=FieldValue.present("PO-2026-001", source=ExtractionSource.TEXT, confidence=0.95),
    )
    llm = ExtractedInvoice(
        vendor_name=FieldValue.present(
            "A Different Vendor Name", source=ExtractionSource.LLM, confidence=0.8
        ),
        due_date=FieldValue.present(
            "2026-04-20", source=ExtractionSource.LLM, confidence=0.8
        ),
        po_number=FieldValue.present("PO-9999-999", source=ExtractionSource.LLM, confidence=0.8),
        method="llm",
        llm_used=True,
    )

    merged = merge_extractions(deterministic, llm)

    assert merged.vendor_name.value == "Sunrise Office Supplies Pvt Ltd"
    assert merged.po_number.value == "PO-2026-001"
    assert merged.due_date.value == "2026-04-20"
    assert merged.llm_used is True
    assert merged.method == "text+llm"
    assert any("LLM supplied due date" in warning for warning in merged.warnings)
    assert any("disagreed" in warning for warning in merged.warnings)
