from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from app.models.enums import STAGE_ORDER, Decision, FindingPolicy
from app.services.results import FindingDraft, jsonable

POLICY_ORDER = (
    FindingPolicy.HARD_REJECT,
    FindingPolicy.REVIEW_BLOCKING,
    FindingPolicy.REVIEW_OVERRIDEABLE,
    FindingPolicy.INFO,
)


@dataclass
class DecisionResult:
    decision: Decision
    reason: str
    next_action: str
    findings: list[FindingDraft] = field(default_factory=list)
    explanation: dict[str, Any] = field(default_factory=dict)


def _group(findings: Sequence[FindingDraft]) -> dict[FindingPolicy, list[FindingDraft]]:
    grouped: dict[FindingPolicy, list[FindingDraft]] = {policy: [] for policy in POLICY_ORDER}
    for finding in findings:
        grouped[finding.policy].append(finding)
    return grouped


def _summarize(findings: Sequence[FindingDraft], limit: int = 3) -> str:
    messages = [finding.message for finding in findings]
    shown = messages[:limit]
    summary = "; ".join(shown)
    if len(messages) > limit:
        summary += f"; and {len(messages) - limit} more"
    return summary


def decide(
    findings: Sequence[FindingDraft],
    *,
    values: Mapping[str, Any] | None = None,
) -> DecisionResult:
    ordered_findings = sorted(
        findings,
        key=lambda finding: (
            POLICY_ORDER.index(finding.policy),
            STAGE_ORDER.index(finding.stage),
            finding.code,
        ),
    )
    grouped = _group(ordered_findings)
    hard = grouped[FindingPolicy.HARD_REJECT]
    blocking = grouped[FindingPolicy.REVIEW_BLOCKING]
    overrideable = grouped[FindingPolicy.REVIEW_OVERRIDEABLE]
    info = grouped[FindingPolicy.INFO]

    counts = {
        "hard_reject": len(hard),
        "review_blocking": len(blocking),
        "review_overrideable": len(overrideable),
        "info": len(info),
        "total": len(ordered_findings),
    }

    if hard:
        decision = Decision.REJECTED
        reason = f"Rejected due to {len(hard)} hard business-rule violation(s): {_summarize(hard)}"
        next_action = (
            "Do not pay this invoice. Correct the invoice or master data issue and resubmit a corrected invoice."
        )
    elif blocking or overrideable:
        decision = Decision.NEEDS_REVIEW
        parts: list[str] = []
        if blocking:
            parts.append(
                f"{len(blocking)} blocking finding(s) must be resolved: {_summarize(blocking)}"
            )
        if overrideable:
            parts.append(
                f"{len(overrideable)} overrideable finding(s) require a documented decision: {_summarize(overrideable)}"
            )
        reason = "Manual review required. " + " ".join(parts)
        if blocking and overrideable:
            next_action = (
                "Resolve the blocking findings by correcting the invoice or master data; a documented "
                "review reason is also required for any overrideable findings accepted by the reviewer."
            )
        elif blocking:
            next_action = (
                "Resolve the blocking findings by correcting the invoice or master data and re-evaluate."
            )
        else:
            next_action = (
                "Review the overrideable findings and either correct the invoice data or approve with a documented reason."
            )
    else:
        decision = Decision.APPROVED
        reason = "All required validation, vendor, purchase-order, duplicate, and reconciliation checks passed."
        if info:
            reason += f" {len(info)} informational note(s) recorded."
        next_action = "Invoice is approved and eligible for payment scheduling."

    explanation = {
        "decision": decision.value,
        "reason": reason,
        "next_action": next_action,
        "summary": counts,
        "policies": {
            "hard_reject": [finding.to_dict() for finding in hard],
            "review_blocking": [finding.to_dict() for finding in blocking],
            "review_overrideable": [finding.to_dict() for finding in overrideable],
            "info": [finding.to_dict() for finding in info],
        },
        "findings": [finding.to_dict() for finding in ordered_findings],
        "values": jsonable(dict(values)) if values is not None else {},
    }

    return DecisionResult(
        decision=decision,
        reason=reason,
        next_action=next_action,
        findings=ordered_findings,
        explanation=jsonable(explanation),
    )
