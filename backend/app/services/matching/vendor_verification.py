from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

from rapidfuzz import fuzz

from app.core.config import Settings, get_settings
from app.models.enums import FindingPolicy, ProcessingStage, VendorStatus
from app.models.vendor import Vendor
from app.services.extraction.types import ExtractedInvoice, field_str
from app.services.normalization import normalize_tax_id, normalize_vendor_name
from app.services.results import FindingDraft, jsonable, make_finding

STAGE = ProcessingStage.VENDOR_VERIFICATION

STRONG_NAME_SCORE = 88.0
FUZZY_NAME_SCORE = 90.0
UNCERTAIN_NAME_SCORE = 80.0
NAME_CONFLICT_SCORE = 70.0
AMBIGUITY_GAP = 3.0


@dataclass
class VendorVerificationResult:
    vendor: Vendor | None
    findings: list[FindingDraft] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def matched_vendor_id(self) -> int | None:
        return self.vendor.id if self.vendor is not None else None


def _normalized_name(vendor: Vendor) -> str:
    return vendor.normalized_name or normalize_vendor_name(vendor.name)


def _vendor_summary(vendor: Vendor) -> dict[str, Any]:
    return {
        "vendor_id": vendor.id,
        "name": vendor.name,
        "tax_id": vendor.tax_id,
        "status": vendor.status,
    }


def _score_name(normalized_name: str, vendors: Sequence[Vendor]) -> list[tuple[float, Vendor]]:
    scored = [
        (float(fuzz.token_sort_ratio(normalized_name, _normalized_name(vendor))), vendor)
        for vendor in vendors
    ]
    scored.sort(key=lambda item: (item[0], item[1].name), reverse=True)
    return scored


def _candidate_details(scored: Sequence[tuple[float, Vendor]], limit: int = 3) -> list[dict[str, Any]]:
    return [
        {
            "vendor_id": vendor.id,
            "vendor_name": vendor.name,
            "tax_id": vendor.tax_id,
            "status": vendor.status,
            "score": round(score, 2),
        }
        for score, vendor in scored[:limit]
    ]


def verify_vendor(
    invoice: ExtractedInvoice,
    vendors: Sequence[Vendor],
    settings: Settings | None = None,
) -> VendorVerificationResult:
    settings = settings or get_settings()
    findings: list[FindingDraft] = []

    raw_name = (field_str(invoice.vendor_name) or "").strip() or None
    raw_tax_id = (field_str(invoice.vendor_tax_id) or "").strip() or None
    normalized_name = normalize_vendor_name(raw_name)
    normalized_tax = normalize_tax_id(raw_tax_id)

    details: dict[str, Any] = {
        "input": {
            "vendor_name": raw_name,
            "vendor_tax_id": raw_tax_id,
            "normalized_vendor_name": normalized_name or None,
            "normalized_tax_id": normalized_tax or None,
        },
        "method": "none",
        "matched_vendor": None,
        "name_similarity": None,
        "candidates": [],
    }

    def add(
        code: str,
        policy: FindingPolicy,
        message: str,
        *,
        field_name: str | None = None,
        finding_details: dict[str, Any] | None = None,
    ) -> None:
        findings.append(
            make_finding(
                STAGE,
                code,
                policy,
                message,
                field=field_name,
                details=finding_details,
            )
        )

    def finish(vendor: Vendor | None, method: str, *, similarity: float | None = None) -> VendorVerificationResult:
        details["method"] = method
        details["name_similarity"] = round(similarity, 2) if similarity is not None else None
        details["matched_vendor"] = _vendor_summary(vendor) if vendor is not None else None
        if vendor is not None and vendor.status != VendorStatus.APPROVED:
            add(
                "VENDOR_NOT_APPROVED",
                FindingPolicy.HARD_REJECT,
                f"Vendor {vendor.name} has status {vendor.status.value} and cannot be used for payment.",
                field_name="vendor_name",
                finding_details={
                    "vendor_id": vendor.id,
                    "vendor_name": vendor.name,
                    "status": vendor.status,
                },
            )
        details["findings_count"] = len(findings)
        return VendorVerificationResult(
            vendor=vendor,
            findings=findings,
            details=jsonable(details),
        )

    if raw_tax_id is not None and len(normalized_tax) < 5:
        add(
            "INVALID_VENDOR_TAX_ID",
            FindingPolicy.REVIEW_BLOCKING,
            "The extracted vendor tax ID is not in a usable format.",
            field_name="vendor_tax_id",
            finding_details={"vendor_tax_id": raw_tax_id, "normalized_tax_id": normalized_tax},
        )
        return finish(None, "none")

    scored = _score_name(normalized_name, vendors) if normalized_name else []
    details["candidates"] = _candidate_details(scored)

    if normalized_tax:
        tax_matches = [
            vendor for vendor in vendors if normalize_tax_id(vendor.tax_id) == normalized_tax
        ]
        if len(tax_matches) > 1:
            add(
                "AMBIGUOUS_VENDOR",
                FindingPolicy.REVIEW_BLOCKING,
                "Multiple vendors share the extracted tax ID.",
                field_name="vendor_tax_id",
                finding_details={"candidates": [_vendor_summary(v) for v in tax_matches]},
            )
            return finish(None, "none")

        if len(tax_matches) == 1:
            tax_vendor = tax_matches[0]
            similarity: float | None = None
            if normalized_name:
                similarity = float(
                    fuzz.token_sort_ratio(normalized_name, _normalized_name(tax_vendor))
                )
                if normalized_name == _normalized_name(tax_vendor) or similarity >= STRONG_NAME_SCORE:
                    if normalized_name != _normalized_name(tax_vendor):
                        add(
                            "VENDOR_NAME_VARIATION",
                            FindingPolicy.INFO,
                            f"The printed vendor name differs slightly from the registered name for tax ID {tax_vendor.tax_id}.",
                            field_name="vendor_name",
                            finding_details={
                                "extracted_name": raw_name,
                                "registered_name": tax_vendor.name,
                                "similarity": round(similarity, 2),
                            },
                        )
                    return finish(tax_vendor, "tax_id", similarity=similarity)
                if similarity >= NAME_CONFLICT_SCORE:
                    add(
                        "VENDOR_NAME_MISMATCH",
                        FindingPolicy.REVIEW_OVERRIDEABLE,
                        "The vendor tax ID matches a registered vendor, but the printed vendor name differs materially.",
                        field_name="vendor_name",
                        finding_details={
                            "vendor_id": tax_vendor.id,
                            "extracted_name": raw_name,
                            "registered_name": tax_vendor.name,
                            "similarity": round(similarity, 2),
                            "threshold": STRONG_NAME_SCORE,
                        },
                    )
                    return finish(tax_vendor, "tax_id", similarity=similarity)

                add(
                    "VENDOR_IDENTITY_CONFLICT",
                    FindingPolicy.REVIEW_BLOCKING,
                    "The vendor tax ID and printed vendor name conflict, so the vendor cannot be reliably identified.",
                    field_name="vendor_name",
                    finding_details={
                        "tax_matched_vendor": _vendor_summary(tax_vendor),
                        "extracted_name": raw_name,
                        "registered_name": tax_vendor.name,
                        "similarity": round(similarity, 2),
                        "name_candidates": _candidate_details(scored),
                    },
                )
                return finish(None, "none", similarity=similarity)
            return finish(tax_vendor, "tax_id", similarity=similarity)

        name_candidate = None
        if normalized_name:
            exact = [
                vendor
                for vendor in vendors
                if normalized_name == _normalized_name(vendor)
            ]
            if len(exact) == 1:
                name_candidate = exact[0]
            elif scored and scored[0][0] >= STRONG_NAME_SCORE:
                name_candidate = scored[0][1]
        if name_candidate is not None:
            add(
                "VENDOR_TAX_ID_MISMATCH",
                FindingPolicy.REVIEW_BLOCKING,
                "The extracted vendor tax ID does not match the vendor identified by the printed vendor name.",
                field_name="vendor_tax_id",
                finding_details={
                    "extracted_tax_id": raw_tax_id,
                    "name_matched_vendor": _vendor_summary(name_candidate),
                    "registered_tax_id": name_candidate.tax_id,
                },
            )
        else:
            add(
                "UNKNOWN_VENDOR",
                FindingPolicy.REVIEW_BLOCKING,
                "The extracted vendor does not match any vendor in the vendor master.",
                field_name="vendor_tax_id",
                finding_details={
                    "vendor_name": raw_name,
                    "vendor_tax_id": raw_tax_id,
                    "candidates": _candidate_details(scored),
                },
            )
        return finish(None, "none")

    if not normalized_name:
        add(
            "UNKNOWN_VENDOR",
            FindingPolicy.REVIEW_BLOCKING,
            "The invoice does not contain enough vendor information to identify a vendor.",
            field_name="vendor_name",
        )
        return finish(None, "none")

    exact_matches = [
        vendor for vendor in vendors if normalized_name == _normalized_name(vendor)
    ]
    if len(exact_matches) > 1:
        add(
            "AMBIGUOUS_VENDOR",
            FindingPolicy.REVIEW_BLOCKING,
            "Multiple vendors match the extracted vendor name exactly.",
            field_name="vendor_name",
            finding_details={"candidates": [_vendor_summary(v) for v in exact_matches]},
        )
        return finish(None, "none")
    if len(exact_matches) == 1:
        return finish(exact_matches[0], "name_exact", similarity=100.0)

    if not scored or scored[0][0] < UNCERTAIN_NAME_SCORE:
        add(
            "UNKNOWN_VENDOR",
            FindingPolicy.REVIEW_BLOCKING,
            "The extracted vendor does not match any vendor in the vendor master.",
            field_name="vendor_name",
            finding_details={
                "vendor_name": raw_name,
                "candidates": _candidate_details(scored),
            },
        )
        return finish(None, "none")

    top_score, top_vendor = scored[0]
    if top_score < FUZZY_NAME_SCORE:
        add(
            "VENDOR_MATCH_UNCERTAIN",
            FindingPolicy.REVIEW_BLOCKING,
            "The vendor name only partially matches registered vendors and needs verification.",
            field_name="vendor_name",
            finding_details={
                "vendor_name": raw_name,
                "best_score": round(top_score, 2),
                "threshold": FUZZY_NAME_SCORE,
                "candidates": _candidate_details(scored),
            },
        )
        return finish(None, "none", similarity=top_score)

    strong_candidates = [item for item in scored if item[0] >= STRONG_NAME_SCORE]
    if len(strong_candidates) > 1 and top_score - strong_candidates[1][0] < AMBIGUITY_GAP:
        add(
            "AMBIGUOUS_VENDOR",
            FindingPolicy.REVIEW_BLOCKING,
            "The extracted vendor name matches multiple vendors similarly.",
            field_name="vendor_name",
            finding_details={"candidates": _candidate_details(strong_candidates)},
        )
        return finish(None, "none", similarity=top_score)

    add(
        "VENDOR_FUZZY_MATCH",
        FindingPolicy.REVIEW_OVERRIDEABLE,
        "The vendor was matched by a close name match without a tax ID; verify the vendor identity.",
        field_name="vendor_name",
        finding_details={
            "vendor_id": top_vendor.id,
            "extracted_name": raw_name,
            "registered_name": top_vendor.name,
            "similarity": round(top_score, 2),
        },
    )
    return finish(top_vendor, "name_fuzzy", similarity=top_score)
