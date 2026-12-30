from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.api.schemas import ReviewCorrections
from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError, ValidationAppError
from app.models import (
    AuditLog,
    Decision,
    FindingPolicy,
    Invoice,
    InvoiceStatus,
    ProcessingRun,
    PurchaseOrder,
    ReviewDecision,
    RunStatus,
    Vendor,
)
from app.models.base import utcnow
from app.services.decision_engine import DecisionResult, decide
from app.services.duplicate_detection import DuplicateDetectionResult, detect_duplicates
from app.services.extraction.types import (
    ExtractedInvoice,
    ExtractedLineItem,
    ExtractionSource,
    FieldValue,
    restore_extraction,
)
from app.services.matching import match_purchase_order, verify_vendor
from app.services.reconciliation import ReconciliationResult, reconcile_invoice
from app.services.results import FindingDraft, jsonable
from app.services.validation import ValidationResult, validate_invoice
from app.services.workflow import (
    acquire_advisory_lock,
    add_consumption,
    apply_extraction_to_invoice,
    build_decision_values,
    load_consumption_maps,
)

STRING_CORRECTION_FIELDS = {
    "vendor_name",
    "vendor_tax_id",
    "invoice_number",
    "po_number",
    "currency",
}
DECIDED_INVOICE_STATUSES = (
    InvoiceStatus.APPROVED,
    InvoiceStatus.NEEDS_REVIEW,
    InvoiceStatus.REJECTED,
)
TERMINAL_REVIEW_STATUS = {
    Decision.APPROVED: InvoiceStatus.APPROVED,
    Decision.REJECTED: InvoiceStatus.REJECTED,
}


@dataclass
class _Evaluation:
    extraction: ExtractedInvoice
    validation: ValidationResult
    vendor_result: Any
    po_result: Any
    purchase_order: PurchaseOrder | None
    duplicate_result: DuplicateDetectionResult
    reconciliation_result: ReconciliationResult
    decision_result: DecisionResult
    hard_findings: list[FindingDraft]
    blocking_findings: list[FindingDraft]
    overrideable_findings: list[FindingDraft]


def _apply_corrections(
    extraction: ExtractedInvoice,
    corrections: ReviewCorrections | None,
) -> tuple[ExtractedInvoice, dict[str, Any]]:
    updated = extraction.model_copy(deep=True)
    applied: dict[str, Any] = {}
    if corrections is None:
        return updated, applied

    for field_name in corrections.model_fields_set:
        if field_name == "line_items":
            raw_items = corrections.line_items or []
            updated.line_items = [
                ExtractedLineItem(
                    description=(item.description.strip() or None)
                    if item.description is not None
                    else None,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    total=item.total,
                    source=ExtractionSource.MANUAL,
                    confidence=1.0,
                )
                for item in raw_items
            ]
            updated.line_items_source = ExtractionSource.MANUAL
            updated.line_items_confidence = 1.0
            updated.line_items_raw = None
            applied["line_items"] = [
                {
                    "description": item.description,
                    "quantity": item.quantity,
                    "unit_price": item.unit_price,
                    "total": item.total,
                }
                for item in updated.line_items
            ]
            continue

        value = getattr(corrections, field_name)
        if field_name in STRING_CORRECTION_FIELDS and isinstance(value, str):
            value = value.strip() or None
        if value is None:
            setattr(updated, field_name, FieldValue.missing())
        else:
            setattr(
                updated,
                field_name,
                FieldValue.present(value, source=ExtractionSource.MANUAL, confidence=1.0),
            )
        applied[field_name] = value
    return updated, applied


def _evaluate(
    session: Session,
    invoice: Invoice,
    extraction: ExtractedInvoice,
    settings: Settings,
) -> _Evaluation:
    vendors = list(session.scalars(select(Vendor).order_by(Vendor.id)))
    vendor_result = verify_vendor(extraction, vendors, settings)
    if vendor_result.vendor is not None:
        acquire_advisory_lock(session, f"vendor:{vendor_result.vendor.id}")

    purchase_orders = list(
        session.scalars(
            select(PurchaseOrder)
            .options(selectinload(PurchaseOrder.items))
            .order_by(PurchaseOrder.id)
        )
    )
    consumed_by_po, consumed_item_qty = load_consumption_maps(session)
    po_result = match_purchase_order(
        extraction,
        vendor_result.vendor,
        purchase_orders,
        consumed_by_po,
        settings,
    )
    purchase_order = po_result.purchase_order if po_result.matched else None
    if purchase_order is not None:
        session.execute(
            select(PurchaseOrder.id)
            .where(PurchaseOrder.id == purchase_order.id)
            .with_for_update()
        ).scalar_one()

    candidate_stmt = (
        select(Invoice)
        .options(selectinload(Invoice.runs))
        .where(
            Invoice.id != invoice.id,
            Invoice.status.in_(DECIDED_INVOICE_STATUSES),
        )
    )
    if vendor_result.vendor is not None:
        candidate_stmt = candidate_stmt.where(
            or_(
                Invoice.content_sha256 == invoice.content_sha256,
                Invoice.vendor_id == vendor_result.vendor.id,
            )
        )
    else:
        candidate_stmt = candidate_stmt.where(Invoice.content_sha256 == invoice.content_sha256)
    existing_invoices = list(session.scalars(candidate_stmt.order_by(Invoice.id)))
    duplicate_result = detect_duplicates(
        extraction,
        content_sha256=invoice.content_sha256,
        vendor_id=vendor_result.vendor.id if vendor_result.vendor is not None else None,
        existing_invoices=existing_invoices,
        current_invoice_id=invoice.id,
        settings=settings,
    )

    consumed_total = (
        consumed_by_po.get(purchase_order.id, Decimal("0"))
        if purchase_order is not None
        else None
    )
    consumed_items = (
        {
            item.id: consumed_item_qty.get(item.id, Decimal("0"))
            for item in purchase_order.items
        }
        if purchase_order is not None
        else None
    )
    reconciliation_result = reconcile_invoice(
        extraction,
        purchase_order,
        consumed_total=consumed_total,
        consumed_item_quantities=consumed_items,
        settings=settings,
    )

    validation = validate_invoice(extraction, settings)
    all_findings = [
        *validation.findings,
        *vendor_result.findings,
        *po_result.findings,
        *duplicate_result.findings,
        *reconciliation_result.findings,
    ]
    values = build_decision_values(
        extraction,
        vendor_result,
        po_result,
        purchase_order,
        consumed_total,
        duplicate_result,
        reconciliation_result,
    )
    decision_result = decide(all_findings, values=values)
    return _Evaluation(
        extraction=extraction,
        validation=validation,
        vendor_result=vendor_result,
        po_result=po_result,
        purchase_order=purchase_order,
        duplicate_result=duplicate_result,
        reconciliation_result=reconciliation_result,
        decision_result=decision_result,
        hard_findings=[f for f in all_findings if f.policy == FindingPolicy.HARD_REJECT],
        blocking_findings=[f for f in all_findings if f.policy == FindingPolicy.REVIEW_BLOCKING],
        overrideable_findings=[
            f for f in all_findings if f.policy == FindingPolicy.REVIEW_OVERRIDEABLE
        ],
    )


def _latest_completed_run(session: Session, invoice_id: int) -> ProcessingRun | None:
    return session.scalar(
        select(ProcessingRun)
        .options(selectinload(ProcessingRun.findings))
        .where(
            ProcessingRun.invoice_id == invoice_id,
            ProcessingRun.status == RunStatus.COMPLETED,
        )
        .order_by(ProcessingRun.id.desc())
        .limit(1)
    )


def submit_review(
    session: Session,
    invoice_id: int,
    *,
    reviewer_name: str,
    decision: Decision,
    reason: str,
    corrections: ReviewCorrections | None,
    settings: Settings,
) -> ReviewDecision:
    reviewer = reviewer_name.strip()
    review_reason = reason.strip()
    if not reviewer:
        raise ValidationAppError("REVIEWER_REQUIRED", "A reviewer name is required.")
    if not review_reason:
        raise ValidationAppError("REVIEW_REASON_REQUIRED", "A review reason is required.")
    if decision not in TERMINAL_REVIEW_STATUS:
        raise ValidationAppError(
            "INVALID_REVIEW_DECISION",
            "A manual review decision must be APPROVED or REJECTED.",
        )

    invoice = session.get(Invoice, invoice_id)
    if invoice is None:
        raise NotFoundError("INVOICE_NOT_FOUND", f"Invoice {invoice_id} was not found.")

    acquire_advisory_lock(session, f"invoice:{invoice.id}")
    acquire_advisory_lock(session, f"file:{invoice.content_sha256}")
    session.refresh(invoice)
    if invoice.status != InvoiceStatus.NEEDS_REVIEW:
        raise ConflictError(
            "INVOICE_NOT_REVIEWABLE",
            f"Invoice {invoice.id} is not awaiting manual review.",
            details={"status": invoice.status.value},
        )

    latest_run = _latest_completed_run(session, invoice.id)
    if latest_run is None or latest_run.decision is None:
        raise ConflictError(
            "NO_COMPLETED_RUN",
            "The invoice has no completed automated decision to review.",
        )
    if not latest_run.extraction_data:
        raise ConflictError(
            "REVIEW_EXTRACTION_MISSING",
            "The completed processing run has no stored extraction data to review.",
        )

    previous_status = invoice.status
    previous_decision = latest_run.decision
    extraction, applied = _apply_corrections(
        restore_extraction(latest_run.extraction_data), corrections
    )
    evaluation = _evaluate(session, invoice, extraction, settings)

    if decision == Decision.APPROVED:
        if evaluation.hard_findings or evaluation.blocking_findings:
            raise ConflictError(
                "REVIEW_APPROVAL_BLOCKED",
                "Manual approval is not allowed while hard-reject or blocking findings remain unresolved.",
                details={
                    "evaluation_decision": evaluation.decision_result.decision.value,
                    "hard_reject_findings": [
                        finding.to_dict() for finding in evaluation.hard_findings
                    ],
                    "review_blocking_findings": [
                        finding.to_dict() for finding in evaluation.blocking_findings
                    ],
                    "review_overrideable_findings": [
                        finding.to_dict() for finding in evaluation.overrideable_findings
                    ],
                },
            )
        if evaluation.purchase_order is None:
            raise ConflictError(
                "REVIEW_APPROVAL_BLOCKED",
                "Manual approval requires a reconciled purchase order.",
            )

    now: datetime = utcnow()
    if applied:
        apply_extraction_to_invoice(session, invoice, extraction)
    invoice.vendor_id = (
        evaluation.vendor_result.vendor.id
        if evaluation.vendor_result.vendor is not None
        else None
    )
    invoice.purchase_order_id = (
        evaluation.purchase_order.id if evaluation.purchase_order is not None else None
    )
    invoice.status = TERMINAL_REVIEW_STATUS[decision]
    invoice.decided_at = now

    overridden_findings = (
        [finding.to_dict() for finding in evaluation.overrideable_findings]
        if decision == Decision.APPROVED
        else []
    )
    evaluation_payload = {
        "decision": evaluation.decision_result.decision.value,
        "reason": evaluation.decision_result.reason,
        "next_action": evaluation.decision_result.next_action,
        "summary": evaluation.decision_result.explanation.get("summary"),
        "findings": evaluation.decision_result.explanation.get("findings", []),
        "values": evaluation.decision_result.explanation.get("values", {}),
        "corrections_applied": applied,
        "evaluated_at": now,
    }
    review = ReviewDecision(
        invoice_id=invoice.id,
        processing_run_id=latest_run.id,
        reviewer_name=reviewer,
        decision=decision,
        reason=review_reason,
        corrections=jsonable(applied) if applied else None,
        overridden_findings=jsonable(overridden_findings) if overridden_findings else None,
        evaluation=jsonable(evaluation_payload),
    )
    session.add(review)

    if decision == Decision.APPROVED:
        assert evaluation.purchase_order is not None
        try:
            add_consumption(
                session,
                latest_run,
                invoice,
                evaluation.purchase_order,
                extraction,
                evaluation.reconciliation_result,
            )
        except ValueError as exc:
            raise ConflictError(
                "REVIEW_APPROVAL_BLOCKED",
                str(exc),
            ) from exc

    try:
        session.flush()
        session.add(
            AuditLog(
                processing_run_id=latest_run.id,
                stage="review",
                event_type="manual_review",
                actor=reviewer[:150],
                details=jsonable(
                    {
                        "review_decision_id": review.id,
                        "decision": decision.value,
                        "previous_status": previous_status,
                        "previous_decision": previous_decision,
                        "reason": review_reason,
                        "corrections": applied or None,
                        "overridden_findings": overridden_findings,
                        "evaluation": {
                            "decision": evaluation.decision_result.decision.value,
                            "reason": evaluation.decision_result.reason,
                            "summary": evaluation.decision_result.explanation.get("summary"),
                            "values": evaluation.decision_result.explanation.get("values", {}),
                        },
                    }
                ),
                timestamp=now,
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "REVIEW_CONFLICT",
            "The review could not be committed because invoice or purchase-order state changed.",
        ) from exc

    return review


__all__ = ["submit_review"]
