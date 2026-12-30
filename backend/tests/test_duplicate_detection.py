from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.models.enums import FindingPolicy, InvoiceStatus
from app.services.duplicate_detection import detect_duplicates
from app.services.normalization import normalize_reference


def existing_invoice(
    invoice_id: int = 10,
    *,
    vendor_id: int | None = 1,
    invoice_number: str | None = "INV-OLD-0001",
    sha: str = "sha-existing",
    status: InvoiceStatus = InvoiceStatus.APPROVED,
    total_amount: Decimal | None = Decimal("24780.00"),
    invoice_date: date | None = date(2026, 3, 15),
    run_ids: tuple[int, ...] = (101,),
):
    return SimpleNamespace(
        id=invoice_id,
        vendor_id=vendor_id,
        invoice_number=invoice_number,
        normalized_invoice_number=normalize_reference(invoice_number),
        content_sha256=sha,
        status=status,
        total_amount=total_amount,
        invoice_date=invoice_date,
        runs=[SimpleNamespace(id=run_id) for run_id in run_ids],
    )


def codes(result) -> set[str]:
    return {finding.code for finding in result.findings}


def test_exact_duplicate_by_vendor_and_invoice_number(invoice_factory, settings):
    invoice = invoice_factory(invoice_number="INV-OLD-0001")
    result = detect_duplicates(
        invoice,
        content_sha256="sha-new",
        vendor_id=1,
        existing_invoices=[existing_invoice(sha="sha-existing")],
        current_invoice_id=99,
        settings=settings,
    )

    assert result.exact_duplicate is True
    finding = next(f for f in result.findings if f.code == "DUPLICATE_INVOICE_NUMBER")
    assert finding.policy == FindingPolicy.HARD_REJECT
    existing = finding.details["existing_invoices"][0]
    assert existing["invoice_id"] == 10
    assert existing["previous_run_id"] == 101
    assert result.potential_duplicate is False


def test_exact_duplicate_by_file_sha_even_for_different_vendor(invoice_factory, settings):
    invoice = invoice_factory(invoice_number="INV-NEW-0002")
    result = detect_duplicates(
        invoice,
        content_sha256="sha-existing",
        vendor_id=1,
        existing_invoices=[
            existing_invoice(
                vendor_id=2,
                invoice_number="INV-OTHER-9999",
                sha="sha-existing",
            )
        ],
        current_invoice_id=99,
        settings=settings,
    )

    assert result.exact_duplicate is True
    finding = next(f for f in result.findings if f.code == "DUPLICATE_FILE")
    assert finding.policy == FindingPolicy.HARD_REJECT
    assert finding.details["existing_invoices"][0]["invoice_id"] == 10


def test_same_file_and_same_number_reports_both_exact_reasons(invoice_factory, settings):
    invoice = invoice_factory(invoice_number="INV-OLD-0001")
    result = detect_duplicates(
        invoice,
        content_sha256="sha-existing",
        vendor_id=1,
        existing_invoices=[existing_invoice()],
        current_invoice_id=99,
        settings=settings,
    )

    assert codes(result) == {"DUPLICATE_FILE", "DUPLICATE_INVOICE_NUMBER"}
    assert all(f.policy == FindingPolicy.HARD_REJECT for f in result.findings)


def test_current_invoice_is_excluded(invoice_factory, settings):
    invoice = invoice_factory(invoice_number="INV-CURRENT-1")
    existing = existing_invoice(
        invoice_id=42,
        invoice_number="INV-CURRENT-1",
        sha="sha-current",
    )
    result = detect_duplicates(
        invoice,
        content_sha256="sha-current",
        vendor_id=1,
        existing_invoices=[existing],
        current_invoice_id=42,
        settings=settings,
    )
    assert result.findings == []


def test_failed_previous_invoice_is_ignored(invoice_factory, settings):
    invoice = invoice_factory(invoice_number="INV-OLD-0001")
    existing_sha_same = existing_invoice(
        invoice_id=10,
        vendor_id=1,
        invoice_number="INV-OLD-0001",
        sha="sha-current",
        status=InvoiceStatus.FAILED,
    )
    result = detect_duplicates(
        invoice,
        content_sha256="sha-current",
        vendor_id=1,
        existing_invoices=[existing_sha_same],
        current_invoice_id=99,
        settings=settings,
    )
    assert result.findings == []


def test_same_number_from_different_vendor_is_not_a_duplicate(invoice_factory, settings):
    invoice = invoice_factory(invoice_number="INV-OLD-0001")
    result = detect_duplicates(
        invoice,
        content_sha256="sha-new",
        vendor_id=1,
        existing_invoices=[existing_invoice(vendor_id=2, sha="sha-existing")],
        current_invoice_id=99,
        settings=settings,
    )
    assert result.findings == []


def test_rejected_previous_invoice_still_blocks_same_number(invoice_factory, settings):
    invoice = invoice_factory(invoice_number="INV-OLD-0001")
    result = detect_duplicates(
        invoice,
        content_sha256="sha-new",
        vendor_id=1,
        existing_invoices=[existing_invoice(status=InvoiceStatus.REJECTED)],
        current_invoice_id=99,
        settings=settings,
    )
    assert result.exact_duplicate is True
    assert "DUPLICATE_INVOICE_NUMBER" in codes(result)


def test_missing_vendor_id_cannot_match_invoice_number(invoice_factory, settings):
    invoice = invoice_factory(invoice_number="INV-OLD-0001")
    result = detect_duplicates(
        invoice,
        content_sha256="sha-new",
        vendor_id=None,
        existing_invoices=[existing_invoice()],
        current_invoice_id=99,
        settings=settings,
    )
    assert result.findings == []


def test_fuzzy_duplicate_same_vendor_amount_and_date(invoice_factory, settings):
    invoice = invoice_factory(invoice_number="INV-TOTALLY-DIFFERENT")
    result = detect_duplicates(
        invoice,
        content_sha256="sha-new",
        vendor_id=1,
        existing_invoices=[existing_invoice(invoice_number="INV-OLD-0001")],
        current_invoice_id=99,
        settings=settings,
    )

    assert result.exact_duplicate is False
    assert result.potential_duplicate is True
    finding = next(f for f in result.findings if f.code == "POTENTIAL_DUPLICATE")
    assert finding.policy == FindingPolicy.REVIEW_OVERRIDEABLE
    candidate = finding.details["candidates"][0]
    assert candidate["invoice_id"] == 10
    assert candidate["previous_run_id"] == 101
    assert "same_vendor_same_amount_close_date" in candidate["reasons"]


def test_fuzzy_date_window_boundary(invoice_factory, settings):
    invoice_two_days = invoice_factory(
        invoice_number="INV-TOTALLY-DIFFERENT",
        invoice_date=date(2026, 3, 17),
    )
    invoice_five_days = invoice_factory(
        invoice_number="INV-TOTALLY-DIFFERENT",
        invoice_date=date(2026, 3, 20),
    )
    existing = existing_invoice(
        invoice_number="INV-OLD-0001",
        invoice_date=date(2026, 3, 15),
    )

    within = detect_duplicates(
        invoice_two_days, content_sha256="sha-new", vendor_id=1,
        existing_invoices=[existing], current_invoice_id=99, settings=settings,
    )
    outside = detect_duplicates(
        invoice_five_days, content_sha256="sha-new", vendor_id=1,
        existing_invoices=[existing], current_invoice_id=99, settings=settings,
    )
    assert "POTENTIAL_DUPLICATE" in codes(within)
    assert outside.findings == []


def test_fuzzy_duplicate_similar_invoice_number_with_far_date(invoice_factory, settings):
    invoice = invoice_factory(
        invoice_number="INV-2026-1002",
        invoice_date=date(2026, 4, 15),
    )
    existing = existing_invoice(
        invoice_number="INV-2026-1001",
        invoice_date=date(2026, 3, 15),
    )
    result = detect_duplicates(
        invoice,
        content_sha256="sha-new",
        vendor_id=1,
        existing_invoices=[existing],
        current_invoice_id=99,
        settings=settings,
    )

    finding = next(f for f in result.findings if f.code == "POTENTIAL_DUPLICATE")
    candidate = finding.details["candidates"][0]
    assert "same_vendor_same_amount_similar_invoice_number" in candidate["reasons"]
    assert candidate["invoice_number_similarity"] >= 85


def test_fuzzy_uses_rounding_tolerance_for_total(invoice_factory, settings):
    within = invoice_factory(
        invoice_number="INV-TOTALLY-DIFFERENT",
        total_amount=Decimal("24780.02"),
    )
    beyond = invoice_factory(
        invoice_number="INV-TOTALLY-DIFFERENT",
        total_amount=Decimal("24780.03"),
    )
    existing = existing_invoice(invoice_number="INV-OLD-0001")

    within_result = detect_duplicates(
        within, content_sha256="sha-new", vendor_id=1,
        existing_invoices=[existing], current_invoice_id=99, settings=settings,
    )
    beyond_result = detect_duplicates(
        beyond, content_sha256="sha-new", vendor_id=1,
        existing_invoices=[existing], current_invoice_id=99, settings=settings,
    )
    assert "POTENTIAL_DUPLICATE" in codes(within_result)
    assert beyond_result.findings == []


def test_fuzzy_skipped_when_total_missing(invoice_factory, settings):
    invoice = invoice_factory(
        invoice_number="INV-TOTALLY-DIFFERENT",
        total_amount=None,
    )
    result = detect_duplicates(
        invoice,
        content_sha256="sha-new",
        vendor_id=1,
        existing_invoices=[existing_invoice(invoice_number="INV-OLD-0001")],
        current_invoice_id=99,
        settings=settings,
    )
    assert result.findings == []
