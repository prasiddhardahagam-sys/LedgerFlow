from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

from app.models.enums import FindingPolicy, PurchaseOrderStatus
from app.models.purchase_order import PurchaseOrder
from app.services.matching import match_purchase_order
from app.services.normalization import normalize_reference


def make_po(
    po_id: int,
    po_number: str,
    vendor_id: int,
    total_amount: Decimal,
    *,
    currency: str = "INR",
    status: PurchaseOrderStatus = PurchaseOrderStatus.APPROVED,
) -> PurchaseOrder:
    return PurchaseOrder(
        id=po_id,
        po_number=po_number,
        normalized_po_number=normalize_reference(po_number),
        vendor_id=vendor_id,
        total_amount=total_amount,
        currency=currency,
        status=status,
    )


def vendor(vendor_id: int = 1, name: str = "Sunrise Office Supplies Pvt Ltd"):
    return SimpleNamespace(id=vendor_id, name=name)


def codes(result) -> set[str]:
    return {finding.code for finding in result.findings}


def test_explicit_po_exact_match(invoice_factory, settings):
    po = make_po(1, "PO-2026-001", 1, Decimal("36580.00"))
    result = match_purchase_order(invoice_factory(), vendor(1), [po], {}, settings)

    assert result.matched is True
    assert result.method == "explicit"
    assert result.purchase_order is po
    assert result.findings == []
    assert result.details["purchase_order"]["remaining_amount"] == "36580.00"


def test_explicit_po_not_found_is_hard_reject(invoice_factory, settings):
    result = match_purchase_order(invoice_factory(po_number="PO-9999-999"), vendor(1), [], {}, settings)

    assert result.matched is False
    assert result.purchase_order is None
    finding = next(f for f in result.findings if f.code == "PO_NOT_FOUND")
    assert finding.policy == FindingPolicy.HARD_REJECT
    assert result.details["method"] == "explicit"


def test_explicit_po_vendor_mismatch_is_hard_reject(invoice_factory, settings):
    po = make_po(2, "PO-2026-002", 2, Decimal("94400.00"))
    result = match_purchase_order(invoice_factory(po_number="PO-2026-002"), vendor(1), [po], {}, settings)

    assert result.matched is False
    assert result.purchase_order is po
    finding = next(f for f in result.findings if f.code == "PO_VENDOR_MISMATCH")
    assert finding.policy == FindingPolicy.HARD_REJECT


def test_explicit_po_not_approved_is_hard_reject(invoice_factory, settings):
    po = make_po(
        7,
        "PO-2026-007",
        2,
        Decimal("14160.00"),
        status=PurchaseOrderStatus.CLOSED,
    )
    result = match_purchase_order(invoice_factory(po_number="PO-2026-007"), vendor(2, "Horizon"), [po], {}, settings)

    assert result.matched is False
    finding = next(f for f in result.findings if f.code == "PO_NOT_APPROVED")
    assert finding.policy == FindingPolicy.HARD_REJECT
    assert finding.details["status"] == "CLOSED"


def test_explicit_po_currency_mismatch_is_hard_reject(invoice_factory, settings):
    po = make_po(1, "PO-2026-001", 1, Decimal("36580.00"), currency="INR")
    result = match_purchase_order(invoice_factory(currency="USD"), vendor(1), [po], {}, settings)

    assert result.matched is False
    finding = next(f for f in result.findings if f.code == "PO_CURRENCY_MISMATCH")
    assert finding.policy == FindingPolicy.HARD_REJECT


def test_explicit_po_with_unverified_vendor_is_blocking(invoice_factory, settings):
    po = make_po(1, "PO-2026-001", 1, Decimal("36580.00"))
    result = match_purchase_order(invoice_factory(), None, [po], {}, settings)

    assert result.matched is False
    assert result.purchase_order is po
    finding = next(f for f in result.findings if f.code == "PO_VENDOR_UNVERIFIED")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING


def test_explicit_po_with_missing_currency_is_blocking(invoice_factory, settings):
    po = make_po(1, "PO-2026-001", 1, Decimal("36580.00"))
    result = match_purchase_order(invoice_factory(currency=None), vendor(1), [po], {}, settings)

    assert result.matched is False
    finding = next(f for f in result.findings if f.code == "PO_CURRENCY_UNVERIFIED")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING


def test_explicit_po_records_committed_consumption(invoice_factory, settings):
    po = make_po(2, "PO-2026-100", 1, Decimal("100000.00"))
    result = match_purchase_order(
        invoice_factory(po_number="PO-2026-100", total_amount=Decimal("30000.00")),
        vendor(1),
        [po],
        {2: Decimal("40000.00")},
        settings,
    )

    assert result.matched is True
    assert result.findings == []
    assert result.details["purchase_order"]["consumed_amount"] == "40000.00"
    assert result.details["purchase_order"]["remaining_amount"] == "60000.00"


def test_explicit_po_does_not_reject_on_balance_here(invoice_factory, settings):
    # Balance and amount reconciliation findings belong to the reconciliation stage.
    po = make_po(2, "PO-2026-100", 1, Decimal("10000.00"))
    result = match_purchase_order(
        invoice_factory(po_number="PO-2026-100", total_amount=Decimal("24780.00")),
        vendor(1),
        [po],
        {},
        settings,
    )
    assert result.matched is True
    assert result.findings == []


def test_missing_po_reference_inferred_when_unique_eligible(invoice_factory, settings):
    approved = make_po(2, "PO-2026-002", 2, Decimal("94400.00"))
    closed = make_po(
        7,
        "PO-2026-007",
        2,
        Decimal("14160.00"),
        status=PurchaseOrderStatus.CLOSED,
    )
    result = match_purchase_order(
        invoice_factory(
            po_number=None,
            total_amount=Decimal("16225.00"),
        ),
        vendor(2, "Horizon Industrial Components Ltd"),
        [approved, closed],
        {},
        settings,
    )

    assert result.matched is True
    assert result.method == "inferred"
    assert result.purchase_order is approved
    finding = next(f for f in result.findings if f.code == "PO_INFERRED")
    assert finding.policy == FindingPolicy.INFO
    candidates = {c["po_number"]: c for c in result.details["candidates"]}
    assert candidates["PO-2026-007"]["eligible"] is False
    assert "po_not_approved" in candidates["PO-2026-007"]["ineligible_reasons"]


def test_missing_po_reference_ambiguous_is_blocking(invoice_factory, settings):
    po1 = make_po(1, "PO-2026-001", 1, Decimal("36580.00"))
    po2 = make_po(2, "PO-2026-100", 1, Decimal("100000.00"))
    result = match_purchase_order(
        invoice_factory(po_number=None, total_amount=Decimal("1416.00")),
        vendor(1),
        [po1, po2],
        {},
        settings,
    )

    assert result.matched is False
    assert result.purchase_order is None
    finding = next(f for f in result.findings if f.code == "PO_AMBIGUOUS")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING
    assert len(finding.details["candidates"]) == 2


def test_missing_po_reference_with_insufficient_balance_is_blocking(invoice_factory, settings):
    po = make_po(2, "PO-2026-100", 1, Decimal("100000.00"))
    result = match_purchase_order(
        invoice_factory(po_number=None, total_amount=Decimal("24780.00")),
        vendor(1),
        [po],
        {2: Decimal("99000.00")},
        settings,
    )

    assert result.matched is False
    finding = next(f for f in result.findings if f.code == "PO_NOT_IDENTIFIED")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING
    assert finding.details["reason"] == "no_eligible_po"
    assert "insufficient_remaining_balance" in finding.details["candidates"][0]["ineligible_reasons"]


def test_missing_po_reference_with_only_one_eligible_after_consumption(invoice_factory, settings):
    po1 = make_po(1, "PO-2026-001", 1, Decimal("36580.00"))
    po2 = make_po(2, "PO-2026-100", 1, Decimal("100000.00"))
    result = match_purchase_order(
        invoice_factory(po_number=None, total_amount=Decimal("24780.00")),
        vendor(1),
        [po1, po2],
        {2: Decimal("99000.00")},
        settings,
    )

    assert result.matched is True
    assert result.purchase_order is po1
    assert result.method == "inferred"


def test_missing_po_reference_without_vendor_is_blocking(invoice_factory, settings):
    po = make_po(1, "PO-2026-001", 1, Decimal("36580.00"))
    result = match_purchase_order(invoice_factory(po_number=None), None, [po], {}, settings)

    assert result.matched is False
    finding = next(f for f in result.findings if f.code == "PO_NOT_IDENTIFIED")
    assert finding.details["reason"] == "vendor_unverified"


def test_missing_po_reference_without_total_is_blocking(invoice_factory, settings):
    po = make_po(1, "PO-2026-001", 1, Decimal("36580.00"))
    result = match_purchase_order(
        invoice_factory(po_number=None, total_amount=None), vendor(1), [po], {}, settings
    )

    assert result.matched is False
    finding = next(f for f in result.findings if f.code == "PO_NOT_IDENTIFIED")
    assert finding.details["reason"] == "missing_invoice_total"


def test_missing_po_reference_without_currency_is_blocking(invoice_factory, settings):
    po = make_po(1, "PO-2026-001", 1, Decimal("36580.00"))
    result = match_purchase_order(
        invoice_factory(po_number=None, currency=None), vendor(1), [po], {}, settings
    )

    assert result.matched is False
    finding = next(f for f in result.findings if f.code == "PO_NOT_IDENTIFIED")
    assert finding.details["reason"] == "missing_currency"


def test_inference_ignores_other_vendors_and_currency_mismatch(invoice_factory, settings):
    po_usd = make_po(1, "PO-2026-001", 1, Decimal("36580.00"), currency="USD")
    other_vendor = make_po(2, "PO-2026-002", 2, Decimal("94400.00"))
    result = match_purchase_order(
        invoice_factory(po_number=None), vendor(1), [po_usd, other_vendor], {}, settings
    )

    assert result.matched is False
    finding = next(f for f in result.findings if f.code == "PO_NOT_IDENTIFIED")
    assert len(finding.details["candidates"]) == 1
    assert "currency_mismatch" in finding.details["candidates"][0]["ineligible_reasons"]
