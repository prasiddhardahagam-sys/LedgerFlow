from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_db
from app.api.serializers import audit_event_dict, finding_dict, invoice_summary
from app.models import (
    AuditLog,
    FindingPolicy,
    Invoice,
    InvoiceStatus,
    ProcessingRun,
)
from app.services.results import jsonable

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard")
def get_dashboard(session: Session = Depends(get_db)) -> dict:
    """Return invoice status counts, approved value, and recent audit activity."""
    rows = session.execute(
        select(Invoice.status, func.count(Invoice.id)).group_by(Invoice.status)
    ).all()
    counts = {
        getattr(status, "value", status): count
        for status, count in rows
    }
    approved_total = session.scalar(
        select(func.coalesce(func.sum(Invoice.total_amount), 0)).where(
            Invoice.status == InvoiceStatus.APPROVED
        )
    )
    total_invoices = sum(counts.values())
    recent_logs = list(
        session.scalars(
            select(AuditLog)
            .options(
                selectinload(AuditLog.run).selectinload(ProcessingRun.invoice)
            )
            .order_by(AuditLog.id.desc())
            .limit(20)
        )
    )
    recent_activity = []
    for log in recent_logs:
        invoice = log.run.invoice if log.run is not None else None
        recent_activity.append(
            {
                **audit_event_dict(log),
                "run_id": log.processing_run_id,
                "invoice_id": invoice.id if invoice is not None else None,
                "invoice_number": invoice.invoice_number if invoice is not None else None,
                "original_filename": invoice.original_filename if invoice is not None else None,
            }
        )
    return jsonable(
        {
            "total_invoices": total_invoices,
            "uploaded_invoices": counts.get(InvoiceStatus.UPLOADED.value, 0),
            "processing_invoices": counts.get(InvoiceStatus.PROCESSING.value, 0),
            "approved_invoices": counts.get(InvoiceStatus.APPROVED.value, 0),
            "needs_review_invoices": counts.get(InvoiceStatus.NEEDS_REVIEW.value, 0),
            "rejected_invoices": counts.get(InvoiceStatus.REJECTED.value, 0),
            "failed_invoices": counts.get(InvoiceStatus.FAILED.value, 0),
            "approved_total_amount": approved_total or Decimal("0"),
            "review_queue_count": counts.get(InvoiceStatus.NEEDS_REVIEW.value, 0),
            "recent_activity": recent_activity,
        }
    )


@router.get("/review-queue")
def get_review_queue(session: Session = Depends(get_db)) -> dict:
    """List invoices awaiting manual review with their latest findings and approval eligibility."""
    invoices = list(
        session.scalars(
            select(Invoice)
            .options(
                selectinload(Invoice.document),
                selectinload(Invoice.vendor),
                selectinload(Invoice.purchase_order),
                selectinload(Invoice.runs).selectinload(ProcessingRun.findings),
            )
            .where(Invoice.status == InvoiceStatus.NEEDS_REVIEW)
            .order_by(Invoice.created_at.desc(), Invoice.id.desc())
        )
    )
    items = []
    for invoice in invoices:
        runs = sorted(invoice.runs, key=lambda run: run.id or 0)
        latest = runs[-1] if runs else None
        findings = (
            sorted(latest.findings, key=lambda finding: finding.id or 0)
            if latest is not None
            else []
        )
        hard = sum(1 for finding in findings if finding.policy == FindingPolicy.HARD_REJECT)
        blocking = sum(
            1 for finding in findings if finding.policy == FindingPolicy.REVIEW_BLOCKING
        )
        overrideable = sum(
            1 for finding in findings if finding.policy == FindingPolicy.REVIEW_OVERRIDEABLE
        )
        informational = sum(1 for finding in findings if finding.policy == FindingPolicy.INFO)
        items.append(
            {
                **invoice_summary(invoice),
                "findings": [finding_dict(finding) for finding in findings],
                "hard_reject_count": hard,
                "review_blocking_count": blocking,
                "review_overrideable_count": overrideable,
                "info_count": informational,
                "can_approve": latest is not None and hard == 0 and blocking == 0,
            }
        )
    return jsonable({"items": items, "total": len(items)})
