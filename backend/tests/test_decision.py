from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

from app.models.enums import Decision, FindingPolicy, InvoiceStatus, ProcessingStage
from app.services.decision_engine import decide
from app.services.results import FindingDraft, make_finding


def make_finding_for(
    code: str,
    policy: FindingPolicy = FindingPolicy.INFO,
    stage: ProcessingStage = ProcessingStage.VALIDATION,
    message: str | None = None,
) -> FindingDraft:
    return make_finding(stage, code, policy, message or f"{code} finding message")


def test_no_findings_is_approved():
    result = decide([])

    assert result.decision == Decision.APPROVED
    assert "All required validation, vendor, purchase-order, duplicate, and reconciliation checks passed." in result.reason
    assert result.next_action == "Invoice is approved and eligible for payment scheduling."
    assert result.findings == []
    assert result.explanation["decision"] == "APPROVED"
    assert result.explanation["summary"] == {
        "hard_reject": 0,
        "review_blocking": 0,
        "review_overrideable": 0,
        "info": 0,
        "total": 0,
    }
    assert result.explanation["policies"] == {
        "hard_reject": [],
        "review_blocking": [],
        "review_overrideable": [],
        "info": [],
    }
    assert result.explanation["values"] == {}


def test_info_only_is_approved_with_info_note():
    finding = make_finding_for("PO_INFERRED", FindingPolicy.INFO, ProcessingStage.PO_MATCHING)
    result = decide([finding])

    assert result.decision == Decision.APPROVED
    assert "1 informational note(s) recorded." in result.reason
    assert result.explanation["summary"] == {
        "hard_reject": 0,
        "review_blocking": 0,
        "review_overrideable": 0,
        "info": 1,
        "total": 1,
    }
    assert [item["code"] for item in result.explanation["policies"]["info"]] == ["PO_INFERRED"]


def test_overrideable_finding_requires_review():
    finding = make_finding_for(
        "LOW_CONFIDENCE",
        FindingPolicy.REVIEW_OVERRIDEABLE,
        ProcessingStage.VALIDATION,
    )
    result = decide([finding])

    assert result.decision == Decision.NEEDS_REVIEW
    assert result.reason.startswith("Manual review required.")
    assert "1 overrideable finding(s) require a documented decision" in result.reason
    assert "blocking finding" not in result.reason
    assert "documented reason" in result.next_action
    assert result.explanation["summary"] == {
        "hard_reject": 0,
        "review_blocking": 0,
        "review_overrideable": 1,
        "info": 0,
        "total": 1,
    }


def test_blocking_finding_requires_review():
    finding = make_finding_for(
        "INVOICE_TOTAL_MISMATCH",
        FindingPolicy.REVIEW_BLOCKING,
        ProcessingStage.VALIDATION,
    )
    result = decide([finding])

    assert result.decision == Decision.NEEDS_REVIEW
    assert "1 blocking finding(s) must be resolved" in result.reason
    assert "overrideable finding" not in result.reason
    assert "Resolve the blocking findings" in result.next_action
    assert "documented reason" not in result.next_action
    assert [item["code"] for item in result.explanation["policies"]["review_blocking"]] == [
        "INVOICE_TOTAL_MISMATCH"
    ]


def test_blocking_and_overrideable_finding_need_both_actions():
    blocking = make_finding_for(
        "TAX_RATE_MISMATCH",
        FindingPolicy.REVIEW_BLOCKING,
        ProcessingStage.RECONCILIATION,
    )
    overrideable = make_finding_for(
        "VENDOR_NAME_FUZZY_MATCH",
        FindingPolicy.REVIEW_OVERRIDEABLE,
        ProcessingStage.VENDOR_VERIFICATION,
    )
    result = decide([overrideable, blocking])

    assert result.decision == Decision.NEEDS_REVIEW
    assert "1 blocking finding(s) must be resolved" in result.reason
    assert "1 overrideable finding(s) require a documented decision" in result.reason
    assert "documented" in result.next_action and "Resolve" in result.next_action
    assert result.explanation["summary"] == {
        "hard_reject": 0,
        "review_blocking": 1,
        "review_overrideable": 1,
        "info": 0,
        "total": 2,
    }


def test_hard_reject_takes_precedence_and_keeps_all_findings():
    hard = make_finding_for(
        "DUPLICATE_FILE",
        FindingPolicy.HARD_REJECT,
        ProcessingStage.DUPLICATE_DETECTION,
    )
    blocking = make_finding_for(
        "PO_NOT_IDENTIFIED",
        FindingPolicy.REVIEW_BLOCKING,
        ProcessingStage.PO_MATCHING,
    )
    overrideable = make_finding_for(
        "LOW_CONFIDENCE",
        FindingPolicy.REVIEW_OVERRIDEABLE,
        ProcessingStage.VALIDATION,
    )
    info = make_finding_for("PO_INFERRED", FindingPolicy.INFO, ProcessingStage.PO_MATCHING)
    result = decide([info, overrideable, blocking, hard])

    assert result.decision == Decision.REJECTED
    assert result.reason.startswith("Rejected due to 1 hard business-rule violation(s):")
    assert "blocking finding" not in result.reason
    assert "overrideable finding" not in result.reason
    assert result.next_action.startswith("Do not pay this invoice.")
    assert result.explanation["summary"] == {
        "hard_reject": 1,
        "review_blocking": 1,
        "review_overrideable": 1,
        "info": 1,
        "total": 4,
    }
    assert [item["code"] for item in result.explanation["policies"]["hard_reject"]] == [
        "DUPLICATE_FILE"
    ]
    assert [item["code"] for item in result.explanation["policies"]["review_blocking"]] == [
        "PO_NOT_IDENTIFIED"
    ]
    assert [item["code"] for item in result.explanation["policies"]["review_overrideable"]] == [
        "LOW_CONFIDENCE"
    ]
    assert [item["code"] for item in result.explanation["policies"]["info"]] == ["PO_INFERRED"]
    assert [item["code"] for item in result.explanation["findings"]] == [
        "DUPLICATE_FILE",
        "PO_NOT_IDENTIFIED",
        "LOW_CONFIDENCE",
        "PO_INFERRED",
    ]


def test_many_hard_findings_are_summarized_with_more_count():
    findings = [
        make_finding_for(
            f"HARD-{index}",
            FindingPolicy.HARD_REJECT,
            ProcessingStage.VALIDATION,
            message=f"Hard rule {index} failed",
        )
        for index in range(1, 6)
    ]
    result = decide(findings)

    assert result.decision == Decision.REJECTED
    assert result.reason.startswith("Rejected due to 5 hard business-rule violation(s):")
    assert "Hard rule 1 failed; Hard rule 2 failed; Hard rule 3 failed; and 2 more" in result.reason
    assert result.explanation["summary"]["hard_reject"] == 5
    assert result.explanation["summary"]["total"] == 5


def test_findings_are_sorted_by_policy_then_processing_stage_then_code():
    findings = [
        make_finding_for("INFO-LATE", FindingPolicy.INFO, ProcessingStage.DECISION),
        make_finding_for(
            "OVERRIDE-1",
            FindingPolicy.REVIEW_OVERRIDEABLE,
            ProcessingStage.RECONCILIATION,
        ),
        make_finding_for("BLOCK-PO", FindingPolicy.REVIEW_BLOCKING, ProcessingStage.PO_MATCHING),
        make_finding_for("HARD-2", FindingPolicy.HARD_REJECT, ProcessingStage.PO_MATCHING),
        make_finding_for("BLOCK-VAL", FindingPolicy.REVIEW_BLOCKING, ProcessingStage.VALIDATION),
        make_finding_for("INFO-EARLY", FindingPolicy.INFO, ProcessingStage.UPLOAD),
        make_finding_for("HARD-1", FindingPolicy.HARD_REJECT, ProcessingStage.PO_MATCHING),
        make_finding_for("HARD-EARLY", FindingPolicy.HARD_REJECT, ProcessingStage.VALIDATION),
    ]
    result = decide(findings)

    assert [finding.code for finding in result.findings] == [
        "HARD-EARLY",
        "HARD-1",
        "HARD-2",
        "BLOCK-VAL",
        "BLOCK-PO",
        "OVERRIDE-1",
        "INFO-EARLY",
        "INFO-LATE",
    ]
    assert [item["code"] for item in result.explanation["findings"]] == [
        finding.code for finding in result.findings
    ]


def test_values_and_explanation_are_json_serializable():
    values = {
        "invoice_number": "INV-TEST-1001",
        "invoice_date": date(2026, 3, 15),
        "invoice_total": Decimal("24780.00"),
        "currency": InvoiceStatus.NEEDS_REVIEW,
        "nested": {"po_total": Decimal("36580.00")},
        "line_totals": [Decimal("15000.00"), Decimal("6000.00")],
    }
    result = decide([], values=values)

    assert result.explanation["values"] == {
        "invoice_number": "INV-TEST-1001",
        "invoice_date": "2026-03-15",
        "invoice_total": "24780.00",
        "currency": "NEEDS_REVIEW",
        "nested": {"po_total": "36580.00"},
        "line_totals": ["15000.00", "6000.00"],
    }
    encoded = json.dumps(result.explanation)
    decoded = json.loads(encoded)
    assert decoded["decision"] == "APPROVED"
    assert decoded["summary"]["total"] == 0
    assert decoded["values"]["invoice_total"] == "24780.00"


def test_decision_exposes_reason_next_action_and_values_for_review():
    finding = make_finding_for(
        "LINE_ITEM_NOT_ON_PO",
        FindingPolicy.REVIEW_BLOCKING,
        ProcessingStage.RECONCILIATION,
        message="Invoice line 3 does not match any PO line.",
    )
    values = {"po_number": "PO-2026-001", "invoice_total": "24780.00"}
    result = decide([finding], values=values)

    assert result.decision == Decision.NEEDS_REVIEW
    assert result.reason == (
        "Manual review required. 1 blocking finding(s) must be resolved: "
        "Invoice line 3 does not match any PO line."
    )
    assert result.next_action
    assert result.explanation["values"] == values
    assert result.explanation["reason"] == result.reason
    assert result.explanation["next_action"] == result.next_action
    assert result.explanation["decision"] == "NEEDS_REVIEW"
