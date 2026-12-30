from __future__ import annotations

from app.models.enums import FindingPolicy, VendorStatus
from app.models.vendor import Vendor
from app.services.matching import verify_vendor
from app.services.normalization import normalize_tax_id, normalize_vendor_name


def make_vendor(
    vendor_id: int,
    name: str,
    tax_id: str,
    status: VendorStatus = VendorStatus.APPROVED,
) -> Vendor:
    return Vendor(
        id=vendor_id,
        name=name,
        normalized_name=normalize_vendor_name(name),
        tax_id=tax_id,
        normalized_tax_id=normalize_tax_id(tax_id),
        status=status,
    )


def vendors():
    return [
        make_vendor(1, "Sunrise Office Supplies Pvt Ltd", "27AABCS1234F1Z5"),
        make_vendor(2, "Horizon Industrial Components Ltd", "27AABCH5678K1Z2"),
        make_vendor(3, "QuickFix Traders", "07AAQCF9012L1Z8", VendorStatus.PENDING),
        make_vendor(4, "Apex Facility Services LLP", "29AAEFA3456M1Z1"),
        make_vendor(5, "Legacy Print Solutions", "33AABCL7777P1Z9", VendorStatus.SUSPENDED),
    ]


def codes(result) -> set[str]:
    return {finding.code for finding in result.findings}


def test_exact_tax_and_name_match(invoice_factory, settings):
    result = verify_vendor(invoice_factory(), vendors(), settings)
    assert result.vendor is not None
    assert result.vendor.id == 1
    assert result.details["method"] == "tax_id"
    assert result.findings == []


def test_tax_id_match_without_name(invoice_factory, settings):
    result = verify_vendor(invoice_factory(vendor_name=None), vendors(), settings)
    assert result.vendor is not None
    assert result.vendor.id == 1
    assert result.details["method"] == "tax_id"
    assert result.findings == []


def test_name_variation_with_matching_tax_id_is_info_only(invoice_factory, settings):
    result = verify_vendor(
        invoice_factory(vendor_name="Sunrise Office Supply Pvt Ltd"), vendors(), settings
    )
    assert result.vendor is not None
    assert result.vendor.id == 1
    assert codes(result) == {"VENDOR_NAME_VARIATION"}
    finding = next(f for f in result.findings if f.code == "VENDOR_NAME_VARIATION")
    assert finding.policy == FindingPolicy.INFO
    assert finding.details["similarity"] >= 88


def test_unapproved_vendor_is_hard_rejected(invoice_factory, settings):
    result = verify_vendor(
        invoice_factory(
            vendor_name="QuickFix Traders",
            vendor_tax_id="07AAQCF9012L1Z8",
            po_number="PO-2026-006",
        ),
        vendors(),
        settings,
    )
    assert result.vendor is not None
    assert result.vendor.id == 3
    finding = next(f for f in result.findings if f.code == "VENDOR_NOT_APPROVED")
    assert finding.policy == FindingPolicy.HARD_REJECT
    assert finding.details["status"] == "PENDING"


def test_unknown_vendor_is_blocking_review(invoice_factory, settings):
    result = verify_vendor(
        invoice_factory(vendor_name="Acme Supplies", vendor_tax_id="27AAACA9999A1Z9"),
        vendors(),
        settings,
    )
    assert result.vendor is None
    assert codes(result) == {"UNKNOWN_VENDOR"}
    assert result.findings[0].policy == FindingPolicy.REVIEW_BLOCKING


def test_tax_id_matching_one_vendor_with_conflicting_name_is_blocking(invoice_factory, settings):
    result = verify_vendor(
        invoice_factory(
            vendor_name="Sunrise Office Supplies Pvt Ltd",
            vendor_tax_id="27AABCH5678K1Z2",
        ),
        vendors(),
        settings,
    )
    assert result.vendor is None
    finding = next(f for f in result.findings if f.code == "VENDOR_IDENTITY_CONFLICT")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING
    assert finding.details["tax_matched_vendor"]["vendor_id"] == 2
    assert finding.details["name_candidates"][0]["vendor_id"] == 1


def test_unknown_tax_id_with_matching_name_is_blocking(invoice_factory, settings):
    result = verify_vendor(
        invoice_factory(vendor_tax_id="27AAACS9999F1Z9"), vendors(), settings
    )
    assert result.vendor is None
    finding = next(f for f in result.findings if f.code == "VENDOR_TAX_ID_MISMATCH")
    assert finding.policy == FindingPolicy.REVIEW_BLOCKING
    assert finding.details["name_matched_vendor"]["vendor_id"] == 1


def test_name_exact_match_without_tax_id(invoice_factory, settings):
    result = verify_vendor(invoice_factory(vendor_tax_id=None), vendors(), settings)
    assert result.vendor is not None
    assert result.vendor.id == 1
    assert result.details["method"] == "name_exact"
    assert result.findings == []


def test_fuzzy_name_match_without_tax_id_needs_override(invoice_factory, settings):
    result = verify_vendor(
        invoice_factory(
            vendor_name="Sunrise Office Supply Pvt Ltd", vendor_tax_id=None
        ),
        vendors(),
        settings,
    )
    assert result.vendor is not None
    assert result.vendor.id == 1
    assert result.details["method"] == "name_fuzzy"
    finding = next(f for f in result.findings if f.code == "VENDOR_FUZZY_MATCH")
    assert finding.policy == FindingPolicy.REVIEW_OVERRIDEABLE


def test_duplicate_vendor_names_are_ambiguous(invoice_factory, settings):
    duplicated = [
        make_vendor(10, "Acme Supplies", "27AAACA1111A1Z1"),
        make_vendor(11, "Acme Supplies", "27AAACA2222A1Z2"),
    ]
    result = verify_vendor(
        invoice_factory(vendor_name="Acme Supplies", vendor_tax_id=None),
        duplicated,
        settings,
    )
    assert result.vendor is None
    assert codes(result) == {"AMBIGUOUS_VENDOR"}
    assert result.findings[0].policy == FindingPolicy.REVIEW_BLOCKING


def test_invalid_short_tax_id_is_blocking(invoice_factory, settings):
    result = verify_vendor(
        invoice_factory(vendor_tax_id="123", vendor_name=None), vendors(), settings
    )
    assert result.vendor is None
    assert codes(result) == {"INVALID_VENDOR_TAX_ID"}
    assert result.findings[0].policy == FindingPolicy.REVIEW_BLOCKING


def test_uncertain_name_only_match_is_blocking(invoice_factory, settings):
    result = verify_vendor(
        invoice_factory(
            vendor_name="Apex Facilities LLP", vendor_tax_id=None
        ),
        vendors(),
        settings,
    )
    assert result.vendor is None
    assert codes(result) == {"VENDOR_MATCH_UNCERTAIN"}
    assert result.findings[0].policy == FindingPolicy.REVIEW_BLOCKING
