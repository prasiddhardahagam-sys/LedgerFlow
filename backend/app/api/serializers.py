from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.models import (
    STAGE_ORDER,
    AuditLog,
    Finding,
    Invoice,
    POConsumption,
    ProcessingRun,
    PurchaseOrder,
    ReviewDecision,
    Vendor,
)
from app.services.normalization import to_decimal
from app.services.results import jsonable


def _value(value: Any) -> str | None:
    if value is None:
        return None
    raw = getattr(value, "value", value)
    return str(raw)


def finding_dict(finding: Finding) -> dict[str, Any]:
    return jsonable(
        {
            "id": finding.id,
            "processing_run_id": finding.processing_run_id,
            "stage": finding.stage,
            "code": finding.code,
            "severity": finding.severity,
            "policy": finding.policy,
            "message": finding.message,
            "field": finding.field,
            "details": finding.details,
            "created_at": finding.created_at,
        }
    )


def audit_event_dict(log: AuditLog) -> dict[str, Any]:
    return jsonable(
        {
            "id": log.id,
            "processing_run_id": log.processing_run_id,
            "stage": log.stage,
            "event_type": log.event_type,
            "actor": log.actor,
            "details": log.details,
            "timestamp": log.timestamp,
        }
    )


def _stage_summaries(run: ProcessingRun, logs: list[AuditLog]) -> list[dict[str, Any]]:
    by_stage: dict[str, list[AuditLog]] = {}
    for log in logs:
        by_stage.setdefault(log.stage, []).append(log)

    stages: list[dict[str, Any]] = []
    for stage in STAGE_ORDER:
        stage_logs = by_stage.get(stage.value, [])
        started = next((log for log in stage_logs if log.event_type == "stage_started"), None)
        completed = next(
            (log for log in reversed(stage_logs) if log.event_type == "stage_completed"), None
        )
        failed = next(
            (log for log in reversed(stage_logs) if log.event_type == "stage_failed"), None
        )
        if completed is not None:
            status = "completed"
        elif failed is not None:
            status = "failed"
        elif started is not None and _value(run.status) == "RUNNING":
            status = "running"
        elif started is not None:
            status = "interrupted"
        else:
            status = "pending"

        completed_details = completed.details if completed and completed.details else {}
        failed_details = failed.details if failed and failed.details else {}
        started_details = started.details if started and started.details else {}
        stages.append(
            jsonable(
                {
                    "stage": stage.value,
                    "status": status,
                    "started_at": started_details.get("started_at")
                    or (started.timestamp if started else None),
                    "completed_at": (completed.timestamp if completed else None)
                    or (failed.timestamp if failed else None),
                    "duration_ms": completed_details.get("duration_ms"),
                    "findings_count": completed_details.get("findings_count"),
                    "finding_codes": completed_details.get("finding_codes", []),
                    "summary": completed_details.get("summary"),
                    "error": failed_details.get("message") if failed is not None else None,
                }
            )
        )
    return stages


def run_summary(run: ProcessingRun) -> dict[str, Any]:
    return jsonable(
        {
            "id": run.id,
            "invoice_id": run.invoice_id,
            "attempt": run.attempt,
            "trigger": run.trigger,
            "status": run.status,
            "started_at": run.started_at,
            "completed_at": run.completed_at,
            "decision": run.decision,
            "decision_reason": run.decision_reason,
            "next_action": run.next_action,
            "created_at": run.created_at,
        }
    )


def run_detail(run: ProcessingRun) -> dict[str, Any]:
    findings = sorted(run.findings, key=lambda finding: finding.id or 0)
    logs = sorted(run.audit_logs, key=lambda log: log.id or 0)
    return jsonable(
        {
            **run_summary(run),
            "explanation": run.explanation,
            "extraction_data": run.extraction_data,
            "reconciliation_data": run.reconciliation_data,
            "duplicate_data": run.duplicate_data,
            "findings": [finding_dict(finding) for finding in findings],
            "audit_events": [audit_event_dict(log) for log in logs],
            "stages": _stage_summaries(run, logs),
        }
    )


def invoice_summary(invoice: Invoice) -> dict[str, Any]:
    runs = sorted(invoice.runs, key=lambda run: run.id or 0) if invoice.runs else []
    latest = runs[-1] if runs else None
    vendor = invoice.vendor
    purchase_order = invoice.purchase_order
    return jsonable(
        {
            "id": invoice.id,
            "original_filename": invoice.original_filename,
            "content_type": invoice.content_type,
            "content_sha256": invoice.content_sha256,
            "file_size": invoice.file_size,
            "status": invoice.status,
            "invoice_number": invoice.invoice_number,
            "normalized_invoice_number": invoice.normalized_invoice_number,
            "po_number": invoice.po_number_raw,
            "vendor_id": invoice.vendor_id,
            "vendor_name": invoice.vendor_name_raw or (vendor.name if vendor is not None else None),
            "purchase_order_id": invoice.purchase_order_id,
            "purchase_order_number": purchase_order.po_number if purchase_order is not None else None,
            "invoice_date": invoice.invoice_date,
            "due_date": invoice.due_date,
            "subtotal": invoice.subtotal,
            "tax_amount": invoice.tax_amount,
            "total_amount": invoice.total_amount,
            "currency": invoice.currency,
            "file_path": invoice.file_path,
            "document_url": (
                f"/api/invoices/{invoice.id}/document" if invoice.document is not None else None
            ),
            "created_at": invoice.created_at,
            "updated_at": invoice.updated_at,
            "decided_at": invoice.decided_at,
            "latest_run": run_summary(latest) if latest is not None else None,
        }
    )


def invoice_line_item_dict(line: Any) -> dict[str, Any]:
    return jsonable(
        {
            "id": line.id,
            "line_number": line.line_number,
            "description": line.description,
            "quantity": line.quantity,
            "unit_price": line.unit_price,
            "total_amount": line.total_amount,
        }
    )


def po_item_dict(item: Any) -> dict[str, Any]:
    return jsonable(
        {
            "id": item.id,
            "line_number": item.line_number,
            "description": item.description,
            "quantity": item.quantity,
            "unit_price": item.unit_price,
            "total_amount": item.total_amount,
        }
    )


def vendor_dict(vendor: Vendor, *, purchase_orders_count: int | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": vendor.id,
        "name": vendor.name,
        "normalized_name": vendor.normalized_name,
        "registration_number": vendor.registration_number,
        "tax_id": vendor.tax_id,
        "normalized_tax_id": vendor.normalized_tax_id,
        "status": vendor.status,
        "created_at": vendor.created_at,
    }
    if purchase_orders_count is not None:
        payload["purchase_orders_count"] = purchase_orders_count
    return jsonable(payload)


def purchase_order_summary(
    purchase_order: PurchaseOrder, *, consumed_amount: Decimal | None = None
) -> dict[str, Any]:
    total = to_decimal(purchase_order.total_amount) or Decimal("0")
    consumed = to_decimal(consumed_amount) or Decimal("0")
    items = sorted(purchase_order.items, key=lambda item: item.line_number)
    return jsonable(
        {
            "id": purchase_order.id,
            "po_number": purchase_order.po_number,
            "normalized_po_number": purchase_order.normalized_po_number,
            "vendor_id": purchase_order.vendor_id,
            "vendor_name": (
                purchase_order.vendor.name if purchase_order.vendor is not None else None
            ),
            "subtotal": purchase_order.subtotal,
            "tax_amount": purchase_order.tax_amount,
            "total_amount": purchase_order.total_amount,
            "currency": purchase_order.currency,
            "status": purchase_order.status,
            "tolerance_percentage": purchase_order.tolerance_percentage,
            "consumed_amount": consumed,
            "remaining_amount": total - consumed,
            "created_at": purchase_order.created_at,
            "items": [po_item_dict(item) for item in items],
        }
    )


def purchase_order_detail(
    purchase_order: PurchaseOrder,
    *,
    consumed_amount: Decimal,
    item_consumption: dict[int, dict[str, Decimal]],
) -> dict[str, Any]:
    total = to_decimal(purchase_order.total_amount) or Decimal("0")
    items: list[dict[str, Any]] = []
    for item in sorted(purchase_order.items, key=lambda row: row.line_number):
        usage = item_consumption.get(
            item.id, {"quantity": Decimal("0"), "amount": Decimal("0")}
        )
        consumed_qty = to_decimal(usage.get("quantity")) or Decimal("0")
        consumed_line_amount = to_decimal(usage.get("amount")) or Decimal("0")
        ordered_qty = to_decimal(item.quantity) or Decimal("0")
        line_total = to_decimal(item.total_amount) or Decimal("0")
        items.append(
            jsonable(
                {
                    **po_item_dict(item),
                    "consumed_quantity": consumed_qty,
                    "remaining_quantity": ordered_qty - consumed_qty,
                    "consumed_amount": consumed_line_amount,
                    "remaining_amount": line_total - consumed_line_amount,
                }
            )
        )

    consumptions = sorted(
        purchase_order.consumptions, key=lambda consumption: consumption.id or 0
    )
    return jsonable(
        {
            **purchase_order_summary(purchase_order, consumed_amount=consumed_amount),
            "items": items,
            "consumptions": [
                {
                    "id": consumption.id,
                    "invoice_id": consumption.invoice_id,
                    "invoice_number": (
                        consumption.invoice.invoice_number
                        if consumption.invoice is not None
                        else None
                    ),
                    "processing_run_id": consumption.processing_run_id,
                    "amount": consumption.amount,
                    "source": consumption.source,
                    "created_at": consumption.created_at,
                    "lines": [
                        {
                            "id": line.id,
                            "po_item_id": line.po_item_id,
                            "quantity": line.quantity,
                            "amount": line.amount,
                            "details": line.details,
                        }
                        for line in consumption.lines
                    ],
                }
                for consumption in consumptions
            ],
            "remaining_amount": total - (to_decimal(consumed_amount) or Decimal("0")),
        }
    )


def review_dict(review: ReviewDecision) -> dict[str, Any]:
    return jsonable(
        {
            "id": review.id,
            "invoice_id": review.invoice_id,
            "processing_run_id": review.processing_run_id,
            "reviewer_name": review.reviewer_name,
            "decision": review.decision,
            "reason": review.reason,
            "corrections": review.corrections,
            "overridden_findings": review.overridden_findings,
            "evaluation": review.evaluation,
            "created_at": review.created_at,
        }
    )


def consumption_dict(consumption: POConsumption | None) -> dict[str, Any] | None:
    if consumption is None:
        return None
    return jsonable(
        {
            "id": consumption.id,
            "purchase_order_id": consumption.purchase_order_id,
            "invoice_id": consumption.invoice_id,
            "processing_run_id": consumption.processing_run_id,
            "amount": consumption.amount,
            "source": consumption.source,
            "created_at": consumption.created_at,
            "lines": [
                {
                    "id": line.id,
                    "po_item_id": line.po_item_id,
                    "quantity": line.quantity,
                    "amount": line.amount,
                    "details": line.details,
                }
                for line in consumption.lines
            ],
        }
    )


def invoice_detail(
    invoice: Invoice,
    *,
    po_consumed_amount: Decimal | None = None,
) -> dict[str, Any]:
    runs = sorted(invoice.runs, key=lambda run: run.id or 0) if invoice.runs else []
    latest = runs[-1] if runs else None
    document = invoice.document
    purchase_order = invoice.purchase_order
    reviews = sorted(invoice.review_decisions, key=lambda review: review.id or 0)
    consumptions = sorted(invoice.consumptions, key=lambda item: item.id or 0)
    return jsonable(
        {
            **invoice_summary(invoice),
            "vendor_name_raw": invoice.vendor_name_raw,
            "vendor_tax_id_raw": invoice.vendor_tax_id_raw,
            "po_number_raw": invoice.po_number_raw,
            "po_number_normalized": invoice.po_number_normalized,
            "vendor": vendor_dict(invoice.vendor) if invoice.vendor is not None else None,
            "purchase_order": (
                purchase_order_summary(purchase_order, consumed_amount=po_consumed_amount)
                if purchase_order is not None
                else None
            ),
            "document": (
                {
                    "filename": document.filename,
                    "content_type": document.content_type,
                    "size_bytes": document.size_bytes,
                    "sha256": document.sha256,
                    "url": f"/api/invoices/{invoice.id}/document",
                }
                if document is not None
                else None
            ),
            "line_items": [invoice_line_item_dict(line) for line in invoice.line_items],
            "latest_run": run_detail(latest) if latest is not None else None,
            "processing_history": [run_summary(run) for run in runs],
            "review_decisions": [review_dict(review) for review in reviews],
            "consumption": consumption_dict(consumptions[-1] if consumptions else None),
        }
    )
