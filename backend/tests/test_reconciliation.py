from __future__ import annotations

from decimal import Decimal

from app.models.enums import ExtractionSource, FindingPolicy, PurchaseOrderStatus
from app.models.purchase_order import PurchaseOrder, PurchaseOrderItem
from app.services.extraction.types import ExtractedLineItem
from app.services.normalization import normalize_reference
from app.services.reconciliation import normalize_line_description, reconcile_invoice


def make_item(
    item_id: int,
    line_number: int,
    description: str,
    quantity: str,
    unit_price: str,
    total: str | None = None,
) -> PurchaseOrderItem:
    qty = Decimal(quantity)
    price = Decimal(unit_price)
    return PurchaseOrderItem(
        id=item_id,
        purchase_order_id=1,
        line_number=line_number,
        description=description,
        quantity=qty,
        unit_price=price,
        total_amount=Decimal(total) if total is not None else qty * price,
    )


def make_po(
    *,
    items: list[PurchaseOrderItem] | None = None,
    subtotal: str = "31000.00",
    tax_amount: str = "5580.00",
    total_amount: str = "36580.00",
    tolerance_percentage: str = "2.00",
) -> PurchaseOrder:
    po = PurchaseOrder(
        id=1,
        po_number="PO-2026-001",
        normalized_po_number=normalize_reference("PO-2026-001"),
        vendor_id=1,
        subtotal=Decimal(subtotal),
        tax_amount=Decimal(tax_amount),
        total_amount=Decimal(total_amount),
        currency="INR",
        status=PurchaseOrderStatus.APPROVED,
        tolerance_percentage=Decimal(tolerance_percentage),
    )
    po.items = (
        items
        if items is not None
        else [
            make_item(101, 1, "A4 Copy Paper (80 GSM)", "100", "250"),
            make_item(102, 2, "Black Gel Pens (Pack of 10)", "50", "120"),
        ]
    )
    return po


def make_line(
    description: str | None,
    quantity: str | None,
    unit_price: str | None,
    total: str | None = None,
) -> ExtractedLineItem:
    qty = Decimal(quantity) if quantity is not None else None
    price = Decimal(unit_price) if unit_price is not None else None
    line_total = Decimal(total) if total is not None else None
    if line_total is None and qty is not None and price is not None:
        line_total = qty * price
    return ExtractedLineItem(
        description=description,
        quantity=qty,
        unit_price=price,
        total=line_total,
        source=ExtractionSource.TEXT,
        confidence=0.95,
    )


def base_lines() -> list[ExtractedLineItem]:
    return [
        make_line("A4 Copy Paper (80 GSM)", "60", "250"),
        make_line("Black Gel Pens (Pack of 10)", "50", "120"),
    ]


def codes(result) -> set[str]:
    return {finding.code for finding in result.findings}


def only_finding(result, code: str):
    matches = [finding for finding in result.findings if finding.code == code]
    assert len(matches) == 1
    return matches[0]


def test_no_purchase_order_skips_reconciliation(invoice_factory, settings):
    result = reconcile_invoice(invoice_factory(), None, settings=settings)

    assert result.reconciled is False
    assert result.findings == []
    assert result.details == {
        "status": "skipped",
        "reason": "no_usable_purchase_order",
        "findings_count": 0,
    }


def test_clean_invoice_reconciles_without_findings(invoice_factory, settings):
    result = reconcile_invoice(invoice_factory(), make_po(), settings=settings)

    assert result.reconciled is True
    assert result.findings == []
    assert result.details["status"] == "reconciled"
    assert result.details["findings_count"] == 0
    assert result.details["balance"]["band"] == "ok"
    assert Decimal(result.details["balance"]["remaining_before"]) == Decimal("36580.00")
    assert result.details["tax"]["band"] == "within_tolerance"
    assert Decimal(result.details["tax"]["difference_percentage_points"]) == Decimal("0")
    assert len(result.details["line_items"]) == 2
    assert all(row["matched"] for row in result.details["line_items"])
    assert result.details["unmatched_po_lines"] == []

    checks = {row["po_line_number"]: row for row in result.details["quantity_checks"]}
    assert checks[1]["band"] == "ok"
    assert Decimal(checks[1]["remaining_quantity_before"]) == Decimal("100")
    assert Decimal(checks[1]["cumulative_quantity_after"]) == Decimal("60")
    assert checks[2]["band"] == "ok"
    assert Decimal(checks[2]["remaining_quantity_before"]) == Decimal("50")


def test_balance_excess_at_tolerance_boundary_is_review_blocking(invoice_factory, settings):
    result = reconcile_invoice(
        invoice_factory(total_amount=Decimal("37311.60")),
        make_po(),
        settings=settings,
    )

    assert codes(result) == {"PO_BALANCE_EXCEEDED"}
    finding = only_finding(result, "PO_BALANCE_EXCEEDED")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING
    assert finding.details["band"] == "within_tolerance"
    assert Decimal(finding.details["excess_amount"]) == Decimal("731.60")
    assert Decimal(finding.details["tolerance_amount"]) == Decimal("731.60")
    assert Decimal(finding.details["excess_percentage"]) == Decimal("2.00")


def test_balance_excess_beyond_tolerance_is_hard_reject(invoice_factory, settings):
    result = reconcile_invoice(
        invoice_factory(total_amount=Decimal("37311.61")),
        make_po(),
        settings=settings,
    )

    assert codes(result) == {"PO_BALANCE_EXCEEDED"}
    finding = only_finding(result, "PO_BALANCE_EXCEEDED")
    assert finding.policy == FindingPolicy.HARD_REJECT
    assert finding.details["band"] == "beyond_tolerance"
    assert Decimal(finding.details["excess_amount"]) == Decimal("731.61")
    assert Decimal(result.details["balance"]["excess_amount"]) == Decimal("731.61")


def test_balance_excess_against_remaining_after_consumption_is_blocking(invoice_factory, settings):
    result = reconcile_invoice(
        invoice_factory(),
        make_po(),
        consumed_total=Decimal("11900.00"),
        settings=settings,
    )

    assert codes(result) == {"PO_BALANCE_EXCEEDED"}
    finding = only_finding(result, "PO_BALANCE_EXCEEDED")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING
    assert finding.details["band"] == "within_tolerance"
    assert Decimal(finding.details["consumed_before"]) == Decimal("11900.00")
    assert Decimal(finding.details["remaining_before"]) == Decimal("24680.00")
    assert Decimal(finding.details["excess_amount"]) == Decimal("100.00")
    assert Decimal(finding.details["cumulative_after"]) == Decimal("36680.00")
    assert Decimal(finding.details["variance_vs_po_total_amount"]) == Decimal("-11800.00")


def test_balance_over_remaining_beyond_tolerance_is_hard_reject(invoice_factory, settings):
    result = reconcile_invoice(
        invoice_factory(),
        make_po(),
        consumed_total=Decimal("20000.00"),
        settings=settings,
    )

    assert codes(result) == {"PO_BALANCE_EXCEEDED"}
    finding = only_finding(result, "PO_BALANCE_EXCEEDED")
    assert finding.policy == FindingPolicy.HARD_REJECT
    assert finding.details["band"] == "beyond_tolerance"
    assert Decimal(finding.details["remaining_before"]) == Decimal("16580.00")
    assert Decimal(finding.details["excess_amount"]) == Decimal("8200.00")
    assert Decimal(finding.details["cumulative_after"]) == Decimal("44780.00")


def test_custom_po_tolerance_is_used_for_balance(invoice_factory, settings):
    result = reconcile_invoice(
        invoice_factory(total_amount=Decimal("36950.00")),
        make_po(tolerance_percentage="1.00"),
        settings=settings,
    )

    assert codes(result) == {"PO_BALANCE_EXCEEDED"}
    finding = only_finding(result, "PO_BALANCE_EXCEEDED")
    assert finding.policy == FindingPolicy.HARD_REJECT
    assert Decimal(finding.details["tolerance_percentage"]) == Decimal("1.00")
    assert Decimal(finding.details["tolerance_amount"]) == Decimal("365.80")
    assert Decimal(finding.details["excess_amount"]) == Decimal("370.00")


def test_tax_rate_at_tolerance_boundary_passes(invoice_factory, settings):
    result = reconcile_invoice(
        invoice_factory(
            tax_amount=Decimal("3885.00"),
            total_amount=Decimal("24885.00"),
        ),
        make_po(),
        settings=settings,
    )

    assert result.findings == []
    assert result.details["tax"]["band"] == "within_tolerance"
    assert Decimal(result.details["tax"]["invoice_tax_rate_percentage"]) == Decimal("18.50")
    assert Decimal(result.details["tax"]["po_tax_rate_percentage"]) == Decimal("18.00")
    assert Decimal(result.details["tax"]["difference_percentage_points"]) == Decimal("0.50")


def test_tax_rate_beyond_tolerance_is_review_blocking(invoice_factory, settings):
    result = reconcile_invoice(
        invoice_factory(
            tax_amount=Decimal("3887.10"),
            total_amount=Decimal("24887.10"),
        ),
        make_po(),
        settings=settings,
    )

    assert codes(result) == {"TAX_RATE_MISMATCH"}
    finding = only_finding(result, "TAX_RATE_MISMATCH")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING
    assert finding.field == "tax_amount"
    assert Decimal(finding.details["invoice_tax_rate_percentage"]) == Decimal("18.51")
    assert Decimal(finding.details["po_tax_rate_percentage"]) == Decimal("18.00")
    assert Decimal(finding.details["difference_percentage_points"]) == Decimal("0.51")
    assert Decimal(finding.details["tolerance_percentage_points"]) == Decimal("0.50")


def test_zero_tax_on_po_flags_positive_invoice_tax(invoice_factory, settings):
    result = reconcile_invoice(
        invoice_factory(),
        make_po(subtotal="31000.00", tax_amount="0.00", total_amount="31000.00"),
        settings=settings,
    )

    assert codes(result) == {"TAX_RATE_MISMATCH"}
    finding = only_finding(result, "TAX_RATE_MISMATCH")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING
    assert Decimal(finding.details["po_tax_rate_percentage"]) == Decimal("0.00")
    assert Decimal(finding.details["invoice_tax_rate_percentage"]) == Decimal("18.00")
    assert Decimal(finding.details["difference_percentage_points"]) == Decimal("18.00")


def test_missing_invoice_subtotal_skips_tax_comparison(invoice_factory, settings):
    result = reconcile_invoice(
        invoice_factory(subtotal=None),
        make_po(),
        settings=settings,
    )

    assert result.findings == []
    assert result.details["tax"]["band"] == "not_evaluated"
    assert result.details["tax"]["invoice_tax_rate_percentage"] is None


def test_unit_price_variance_at_po_tolerance_passes(invoice_factory, settings):
    lines = [
        make_line("A4 Copy Paper (80 GSM)", "60", "255.00"),
        make_line("Black Gel Pens (Pack of 10)", "50", "120"),
    ]
    result = reconcile_invoice(
        invoice_factory(line_items=lines),
        make_po(),
        settings=settings,
    )

    assert result.findings == []
    check = result.details["line_items"][0]["unit_price_check"]
    assert check["band"] == "within_tolerance"
    assert Decimal(check["absolute_variance_percentage"]) == Decimal("2.00")


def test_unit_price_variance_within_material_limit_is_overrideable(invoice_factory, settings):
    lines = [
        make_line("A4 Copy Paper (80 GSM)", "60", "260.00"),
        make_line("Black Gel Pens (Pack of 10)", "50", "120"),
    ]
    result = reconcile_invoice(
        invoice_factory(line_items=lines),
        make_po(),
        settings=settings,
    )

    assert codes(result) == {"UNIT_PRICE_VARIANCE"}
    finding = only_finding(result, "UNIT_PRICE_VARIANCE")
    assert finding.policy == FindingPolicy.REVIEW_OVERRIDEABLE
    assert finding.field == "line_items"
    assert finding.details["band"] == "within_material_tolerance"
    assert finding.details["invoice_line_number"] == 1
    assert finding.details["po_line_number"] == 1
    assert Decimal(finding.details["variance_amount"]) == Decimal("10.00")
    assert Decimal(finding.details["variance_percentage"]) == Decimal("4.00")
    assert Decimal(finding.details["absolute_variance_percentage"]) == Decimal("4.00")


def test_unit_price_variance_at_material_limit_is_overrideable(invoice_factory, settings):
    lines = [
        make_line("A4 Copy Paper (80 GSM)", "60", "275.00"),
        make_line("Black Gel Pens (Pack of 10)", "50", "120"),
    ]
    result = reconcile_invoice(
        invoice_factory(line_items=lines),
        make_po(),
        settings=settings,
    )

    assert codes(result) == {"UNIT_PRICE_VARIANCE"}
    finding = only_finding(result, "UNIT_PRICE_VARIANCE")
    assert finding.policy == FindingPolicy.REVIEW_OVERRIDEABLE
    assert finding.details["band"] == "within_material_tolerance"
    assert Decimal(finding.details["absolute_variance_percentage"]) == Decimal("10.00")


def test_unit_price_variance_beyond_material_limit_is_hard_reject(invoice_factory, settings):
    lines = [
        make_line("A4 Copy Paper (80 GSM)", "60", "276.00"),
        make_line("Black Gel Pens (Pack of 10)", "50", "120"),
    ]
    result = reconcile_invoice(
        invoice_factory(line_items=lines),
        make_po(),
        settings=settings,
    )

    assert codes(result) == {"UNIT_PRICE_VARIANCE"}
    finding = only_finding(result, "UNIT_PRICE_VARIANCE")
    assert finding.policy == FindingPolicy.HARD_REJECT
    assert finding.details["band"] == "material"
    assert Decimal(finding.details["variance_amount"]) == Decimal("26.00")
    assert Decimal(finding.details["absolute_variance_percentage"]) == Decimal("10.40")


def test_lower_unit_price_uses_absolute_variance(invoice_factory, settings):
    lines = [
        make_line("A4 Copy Paper (80 GSM)", "60", "240.00"),
        make_line("Black Gel Pens (Pack of 10)", "50", "120"),
    ]
    result = reconcile_invoice(
        invoice_factory(line_items=lines),
        make_po(),
        settings=settings,
    )

    assert codes(result) == {"UNIT_PRICE_VARIANCE"}
    finding = only_finding(result, "UNIT_PRICE_VARIANCE")
    assert finding.policy == FindingPolicy.REVIEW_OVERRIDEABLE
    assert Decimal(finding.details["variance_amount"]) == Decimal("-10.00")
    assert Decimal(finding.details["variance_percentage"]) == Decimal("-4.00")
    assert Decimal(finding.details["absolute_variance_percentage"]) == Decimal("4.00")


def test_positive_invoice_price_against_zero_po_price_is_hard_reject(invoice_factory, settings):
    po = make_po(
        items=[
            make_item(101, 1, "A4 Copy Paper (80 GSM)", "100", "0", total="0"),
            make_item(102, 2, "Black Gel Pens (Pack of 10)", "50", "120"),
        ]
    )
    result = reconcile_invoice(invoice_factory(), po, settings=settings)

    assert codes(result) == {"UNIT_PRICE_VARIANCE"}
    finding = only_finding(result, "UNIT_PRICE_VARIANCE")
    assert finding.policy == FindingPolicy.HARD_REJECT
    assert finding.details["po_unit_price"] == "0"
    assert finding.details["invoice_unit_price"] == "250"
    assert "PO price is zero" in finding.message


def test_invoice_line_not_on_po_is_review_blocking(invoice_factory, settings):
    lines = base_lines() + [make_line("Standing Desk", "1", "1000")]
    result = reconcile_invoice(
        invoice_factory(line_items=lines),
        make_po(),
        settings=settings,
    )

    assert codes(result) == {"LINE_ITEM_NOT_ON_PO"}
    finding = only_finding(result, "LINE_ITEM_NOT_ON_PO")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING
    assert finding.field == "line_items"
    assert finding.details["po_number"] == "PO-2026-001"
    assert finding.details["lines"] == [
        {
            "invoice_line_number": 3,
            "description": "Standing Desk",
            "quantity": "1",
            "unit_price": "1000",
            "total": "1000",
            "reason": "no_matching_po_line",
        }
    ]
    assert [row["matched"] for row in result.details["line_items"]] == [True, True, False]
    assert result.details["line_items"][2]["reason"] == "no_matching_po_line"


def test_invoice_line_with_missing_description_is_unmatched(invoice_factory, settings):
    lines = base_lines() + [make_line(None, "1", "10")]
    result = reconcile_invoice(
        invoice_factory(line_items=lines),
        make_po(),
        settings=settings,
    )

    assert codes(result) == {"LINE_ITEM_NOT_ON_PO"}
    finding = only_finding(result, "LINE_ITEM_NOT_ON_PO")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING
    assert len(finding.details["lines"]) == 1
    line = finding.details["lines"][0]
    assert line["invoice_line_number"] == 3
    assert line["reason"] == "missing_description"


def test_line_description_normalization_matches_variants(invoice_factory, settings):
    assert normalize_line_description(" A4 Copy-Paper (80 GSM) & Ink ") == "a4 copy paper 80 gsm and ink"
    assert normalize_line_description(None) == ""

    lines = [
        make_line("a4 copy-paper 80 gsm", "60", "250"),
        make_line("black gel pens pack of 10", "50", "120"),
    ]
    result = reconcile_invoice(
        invoice_factory(line_items=lines),
        make_po(),
        settings=settings,
    )

    assert result.findings == []
    assert result.details["line_items"][0]["description_similarity"] == 100.0
    assert result.details["line_items"][1]["description_similarity"] == 100.0


def test_po_lines_not_invoiced_are_recorded_but_not_findings(invoice_factory, settings):
    po = make_po(
        items=[
            make_item(101, 1, "A4 Copy Paper (80 GSM)", "100", "250"),
            make_item(102, 2, "Black Gel Pens (Pack of 10)", "50", "120"),
            make_item(103, 3, "Heavy Duty Stapler", "10", "100"),
        ]
    )
    result = reconcile_invoice(invoice_factory(), po, settings=settings)

    assert result.findings == []
    assert result.details["unmatched_po_lines"] == [
        {
            "po_item_id": 103,
            "line_number": 3,
            "description": "Heavy Duty Stapler",
            "quantity": "10",
            "unit_price": "100",
            "total_amount": "1000",
        }
    ]


def test_quantity_excess_at_tolerance_boundary_is_review_blocking(invoice_factory, settings):
    lines = [
        make_line("A4 Copy Paper (80 GSM)", "102.00", "250"),
        make_line("Black Gel Pens (Pack of 10)", "50", "120"),
    ]
    result = reconcile_invoice(
        invoice_factory(line_items=lines),
        make_po(),
        settings=settings,
    )

    assert codes(result) == {"PO_LINE_QUANTITY_EXCEEDED"}
    finding = only_finding(result, "PO_LINE_QUANTITY_EXCEEDED")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING
    assert finding.field == "line_items"
    assert finding.details["band"] == "within_tolerance"
    assert Decimal(finding.details["po_quantity"]) == Decimal("100")
    assert Decimal(finding.details["invoice_quantity"]) == Decimal("102.00")
    assert Decimal(finding.details["excess_quantity"]) == Decimal("2.00")
    assert Decimal(finding.details["tolerance_quantity"]) == Decimal("2.00")
    assert result.details["quantity_checks"][0]["band"] == "within_tolerance"


def test_quantity_excess_beyond_tolerance_is_hard_reject(invoice_factory, settings):
    lines = [
        make_line("A4 Copy Paper (80 GSM)", "103.00", "250"),
        make_line("Black Gel Pens (Pack of 10)", "50", "120"),
    ]
    result = reconcile_invoice(
        invoice_factory(line_items=lines),
        make_po(),
        settings=settings,
    )

    assert codes(result) == {"PO_LINE_QUANTITY_EXCEEDED"}
    finding = only_finding(result, "PO_LINE_QUANTITY_EXCEEDED")
    assert finding.policy == FindingPolicy.HARD_REJECT
    assert finding.details["band"] == "beyond_tolerance"
    assert Decimal(finding.details["excess_quantity"]) == Decimal("3.00")


def test_quantity_uses_consumed_quantities_cumulatively(invoice_factory, settings):
    result = reconcile_invoice(
        invoice_factory(),
        make_po(),
        consumed_item_quantities={101: Decimal("60")},
        settings=settings,
    )

    assert codes(result) == {"PO_LINE_QUANTITY_EXCEEDED"}
    finding = only_finding(result, "PO_LINE_QUANTITY_EXCEEDED")
    assert finding.policy == FindingPolicy.HARD_REJECT
    assert finding.details["po_item_id"] == 101
    assert Decimal(finding.details["consumed_quantity_before"]) == Decimal("60")
    assert Decimal(finding.details["remaining_quantity_before"]) == Decimal("40")
    assert Decimal(finding.details["invoice_quantity"]) == Decimal("60")
    assert Decimal(finding.details["cumulative_quantity_after"]) == Decimal("120")
    assert Decimal(finding.details["excess_quantity"]) == Decimal("20")


def test_quantity_equal_to_remaining_balance_passes(invoice_factory, settings):
    result = reconcile_invoice(
        invoice_factory(),
        make_po(),
        consumed_item_quantities={101: Decimal("40")},
        settings=settings,
    )

    assert result.findings == []
    check = result.details["quantity_checks"][0]
    assert check["band"] == "ok"
    assert Decimal(check["consumed_quantity_before"]) == Decimal("40")
    assert Decimal(check["remaining_quantity_before"]) == Decimal("60")
    assert Decimal(check["cumulative_quantity_after"]) == Decimal("100")
    assert Decimal(check["excess_quantity"]) == Decimal("0")


def test_multiple_invoice_lines_for_same_po_line_are_aggregated(invoice_factory, settings):
    lines = [
        make_line("A4 Copy Paper (80 GSM)", "60", "250"),
        make_line("A4 Copy Paper 80 GSM", "50", "250"),
        make_line("Black Gel Pens (Pack of 10)", "50", "120"),
    ]
    result = reconcile_invoice(
        invoice_factory(line_items=lines),
        make_po(),
        settings=settings,
    )

    assert codes(result) == {"PO_LINE_QUANTITY_EXCEEDED"}
    finding = only_finding(result, "PO_LINE_QUANTITY_EXCEEDED")
    assert finding.policy == FindingPolicy.HARD_REJECT
    assert finding.details["po_item_id"] == 101
    assert Decimal(finding.details["invoice_quantity"]) == Decimal("110")
    assert Decimal(finding.details["excess_quantity"]) == Decimal("10")
    paper_entries = [row for row in result.details["line_items"] if row["po_item_id"] == 101]
    assert len(paper_entries) == 2
    assert all(row["matched"] for row in paper_entries)


def test_missing_quantity_is_not_guessed_by_reconciliation(invoice_factory, settings):
    lines = [
        make_line("A4 Copy Paper (80 GSM)", None, "250", total=None),
        make_line("Black Gel Pens (Pack of 10)", "50", "120"),
    ]
    result = reconcile_invoice(
        invoice_factory(line_items=lines),
        make_po(),
        settings=settings,
    )

    assert result.findings == []
    check = result.details["quantity_checks"][0]
    assert check["band"] == "missing_value"
    assert check["invoice_quantity"] is None
    assert check["cumulative_quantity_after"] is None
