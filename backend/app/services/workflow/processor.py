from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.core.config import Settings, get_settings
from app.core.exceptions import ExtractionError, NotFoundError
from app.models import (
    AuditLog,
    ConsumptionSource,
    Decision,
    Finding,
    FindingPolicy,
    Invoice,
    InvoiceDocument,
    InvoiceLineItem,
    InvoiceStatus,
    POConsumption,
    POItemConsumption,
    ProcessingRun,
    ProcessingStage,
    PurchaseOrder,
    RunStatus,
    Vendor,
)
from app.models.base import utcnow
from app.services.decision_engine import decide
from app.services.duplicate_detection import detect_duplicates
from app.services.extraction import ExtractedInvoice, extract_invoice
from app.services.extraction.types import field_date, field_decimal, field_str
from app.services.matching import match_purchase_order, verify_vendor
from app.services.normalization import normalize_currency, normalize_reference, to_decimal
from app.services.reconciliation import ReconciliationResult, reconcile_invoice
from app.services.results import FindingDraft, jsonable, make_finding
from app.services.validation import ValidationResult, validate_invoice

logger = logging.getLogger(__name__)

Extractor = Callable[[bytes, Settings], ExtractedInvoice]

STAGE_STARTED = "stage_started"
STAGE_COMPLETED = "stage_completed"
STAGE_FAILED = "stage_failed"
RUN_COMPLETED = "run_completed"

DECISION_TO_INVOICE_STATUS = {
    Decision.APPROVED: InvoiceStatus.APPROVED,
    Decision.NEEDS_REVIEW: InvoiceStatus.NEEDS_REVIEW,
    Decision.REJECTED: InvoiceStatus.REJECTED,
}


@dataclass
class ProcessingOutcome:
    run_id: int
    invoice_id: int
    status: RunStatus
    decision: Decision | None
    reason: str | None


@dataclass
class _RunState:
    stage: ProcessingStage = ProcessingStage.UPLOAD


def _default_extractor(content: bytes, settings: Settings) -> ExtractedInvoice:
    return extract_invoice(content, settings)


def _outcome_from_run(run: ProcessingRun) -> ProcessingOutcome:
    return ProcessingOutcome(
        run_id=run.id,
        invoice_id=run.invoice_id,
        status=run.status,
        decision=run.decision,
        reason=run.decision_reason,
    )


def _load_run(session: Session, run_id: int) -> ProcessingRun | None:
    stmt = (
        select(ProcessingRun)
        .options(
            selectinload(ProcessingRun.invoice).selectinload(Invoice.document),
            selectinload(ProcessingRun.invoice).selectinload(Invoice.line_items),
        )
        .where(ProcessingRun.id == run_id)
    )
    return session.scalar(stmt)


def _add_audit(
    session: Session,
    run_id: int,
    stage: ProcessingStage,
    event_type: str,
    *,
    details: dict[str, Any] | None = None,
    actor: str = "system",
    timestamp: datetime | None = None,
) -> None:
    session.add(
        AuditLog(
            processing_run_id=run_id,
            stage=stage.value,
            event_type=event_type,
            actor=actor,
            details=jsonable(details) if details is not None else None,
            timestamp=timestamp or utcnow(),
        )
    )


def _record_stage_started(
    session: Session,
    run_id: int,
    stage: ProcessingStage,
    *,
    timestamp: datetime | None = None,
) -> datetime:
    started_at = timestamp or utcnow()
    _add_audit(
        session,
        run_id,
        stage,
        STAGE_STARTED,
        details={"started_at": started_at.isoformat()},
        timestamp=started_at,
    )
    return started_at


def _record_stage_completed(
    session: Session,
    run_id: int,
    stage: ProcessingStage,
    started_at: datetime,
    *,
    findings: Sequence[FindingDraft] = (),
    summary: dict[str, Any] | None = None,
    timestamp: datetime | None = None,
) -> datetime:
    completed_at = timestamp or utcnow()
    details: dict[str, Any] = {
        "started_at": started_at.isoformat(),
        "completed_at": completed_at.isoformat(),
        "duration_ms": max(0, int((completed_at - started_at).total_seconds() * 1000)),
        "findings_count": len(findings),
        "finding_codes": [finding.code for finding in findings],
    }
    if summary:
        details["summary"] = summary
    _add_audit(
        session,
        run_id,
        stage,
        STAGE_COMPLETED,
        details=details,
        timestamp=completed_at,
    )
    return completed_at


def _finding_row(run_id: int, draft: FindingDraft) -> Finding:
    return Finding(
        processing_run_id=run_id,
        stage=draft.stage,
        code=draft.code,
        severity=draft.severity,
        policy=draft.policy,
        message=draft.message,
        field=draft.field,
        details=draft.details,
    )


def _persist_findings(session: Session, run_id: int, findings: Sequence[FindingDraft]) -> None:
    for finding in findings:
        session.add(_finding_row(run_id, finding))


def acquire_advisory_lock(session: Session, key: str) -> None:
    session.execute(
        text(
            "SELECT pg_advisory_xact_lock(hashtext('ledgerflow_workflow'), hashtext(:key))"
        ),
        {"key": key},
    )


def load_consumption_maps(session: Session) -> tuple[dict[int, Decimal], dict[int, Decimal]]:
    po_rows = session.execute(
        select(POConsumption.purchase_order_id, func.sum(POConsumption.amount)).group_by(
            POConsumption.purchase_order_id
        )
    ).all()
    item_rows = session.execute(
        select(POItemConsumption.po_item_id, func.sum(POItemConsumption.quantity)).group_by(
            POItemConsumption.po_item_id
        )
    ).all()
    consumed_by_po = {
        po_id: Decimal(amount) if amount is not None else Decimal("0")
        for po_id, amount in po_rows
    }
    consumed_item_qty = {
        item_id: Decimal(quantity) if quantity is not None else Decimal("0")
        for item_id, quantity in item_rows
    }
    return consumed_by_po, consumed_item_qty


def apply_extraction_to_invoice(session: Session, invoice: Invoice, extraction: ExtractedInvoice) -> None:
    invoice.vendor_name_raw = field_str(extraction.vendor_name)
    invoice.vendor_tax_id_raw = field_str(extraction.vendor_tax_id)
    invoice.vendor_id = None

    raw_invoice_number = field_str(extraction.invoice_number)
    invoice.invoice_number = raw_invoice_number
    invoice.normalized_invoice_number = normalize_reference(raw_invoice_number) or None

    raw_po_number = field_str(extraction.po_number)
    invoice.po_number_raw = raw_po_number
    invoice.po_number_normalized = normalize_reference(raw_po_number) or None
    invoice.purchase_order_id = None

    invoice.invoice_date = field_date(extraction.invoice_date)
    invoice.due_date = field_date(extraction.due_date)
    invoice.subtotal = field_decimal(extraction.subtotal)
    invoice.tax_amount = field_decimal(extraction.tax_amount)
    invoice.total_amount = field_decimal(extraction.total_amount)
    invoice.currency = normalize_currency(field_str(extraction.currency))

    if invoice.line_items:
        invoice.line_items.clear()
        session.flush()
    for line_number, item in enumerate(extraction.line_items, start=1):
        invoice.line_items.append(
            InvoiceLineItem(
                line_number=line_number,
                description=item.description,
                quantity=item.quantity,
                unit_price=item.unit_price,
                total_amount=item.total,
            )
        )


def build_decision_values(
    extraction: ExtractedInvoice,
    vendor_result,
    po_result,
    purchase_order: PurchaseOrder | None,
    consumed_total: Decimal | None,
    duplicate_result,
    reconciliation_result: ReconciliationResult,
) -> dict[str, Any]:
    invoice_values: dict[str, Any] = {
        "invoice_number": field_str(extraction.invoice_number),
        "invoice_date": field_date(extraction.invoice_date),
        "due_date": field_date(extraction.due_date),
        "currency": normalize_currency(field_str(extraction.currency)),
        "vendor_name": field_str(extraction.vendor_name),
        "vendor_tax_id": field_str(extraction.vendor_tax_id),
        "po_number": field_str(extraction.po_number),
        "subtotal": field_decimal(extraction.subtotal),
        "tax_amount": field_decimal(extraction.tax_amount),
        "total_amount": field_decimal(extraction.total_amount),
        "vendor_id": vendor_result.vendor.id if vendor_result.vendor is not None else None,
        "purchase_order_id": purchase_order.id if purchase_order is not None else None,
    }
    po_values: dict[str, Any] | None = None
    if purchase_order is not None:
        consumed = consumed_total or Decimal("0")
        po_values = {
            "purchase_order_id": purchase_order.id,
            "po_number": purchase_order.po_number,
            "currency": purchase_order.currency,
            "subtotal": purchase_order.subtotal,
            "tax_amount": purchase_order.tax_amount,
            "total_amount": purchase_order.total_amount,
            "tolerance_percentage": purchase_order.tolerance_percentage,
            "consumed_before": consumed,
            "remaining_before": Decimal(purchase_order.total_amount) - consumed,
        }
    return {
        "invoice": invoice_values,
        "purchase_order": po_values,
        "po_matching": {
            "matched": po_result.matched,
            "method": po_result.method,
        },
        "duplicate_detection": {
            "exact_duplicate": duplicate_result.exact_duplicate,
            "potential_duplicate": duplicate_result.potential_duplicate,
        },
        "reconciliation": {
            "reconciled": reconciliation_result.reconciled,
            "status": reconciliation_result.details.get("status"),
        },
        "evaluated_at": utcnow(),
    }


def add_consumption(
    session: Session,
    run: ProcessingRun,
    invoice: Invoice,
    purchase_order: PurchaseOrder,
    extraction: ExtractedInvoice,
    reconciliation_result: ReconciliationResult,
) -> None:
    invoice_total = field_decimal(extraction.total_amount)
    if invoice_total is None or invoice_total <= 0:
        raise ValueError("Approved invoice does not have a positive total amount.")

    buckets: dict[int, dict[str, Any]] = {}
    for entry in reconciliation_result.details.get("line_items", []):
        if not entry.get("matched"):
            continue
        po_item_id = entry.get("po_item_id")
        if po_item_id is None:
            continue
        bucket = buckets.setdefault(
            po_item_id,
            {"quantity": Decimal("0"), "amount": Decimal("0"), "lines": []},
        )
        quantity = to_decimal(entry.get("quantity"))
        if quantity is not None:
            bucket["quantity"] += quantity
        amount = to_decimal(entry.get("total"))
        if amount is None and quantity is not None:
            unit_price = to_decimal(entry.get("unit_price"))
            if unit_price is not None:
                amount = quantity * unit_price
        if amount is not None:
            bucket["amount"] += amount
        bucket["lines"].append(entry.get("invoice_line_number"))

    if not buckets:
        raise ValueError("Approved invoice has no reconciled purchase-order line consumption.")

    consumption = POConsumption(
        purchase_order_id=purchase_order.id,
        invoice_id=invoice.id,
        processing_run_id=run.id,
        amount=invoice_total,
        source=ConsumptionSource.AUTO,
    )
    for po_item_id, bucket in buckets.items():
        consumption.lines.append(
            POItemConsumption(
                po_item_id=po_item_id,
                quantity=bucket["quantity"],
                amount=bucket["amount"],
                details=jsonable({"invoice_line_numbers": bucket["lines"]}),
            )
        )
    session.add(consumption)


def _execute(
    session: Session,
    run: ProcessingRun,
    invoice: Invoice,
    settings: Settings,
    extractor: Extractor,
    state: _RunState,
) -> ProcessingOutcome:
    if run.status != RunStatus.QUEUED:
        return _outcome_from_run(run)

    state.stage = ProcessingStage.UPLOAD
    run.status = RunStatus.RUNNING
    run.started_at = utcnow()
    invoice.status = InvoiceStatus.PROCESSING
    upload_started = _record_stage_started(
        session, run.id, ProcessingStage.UPLOAD, timestamp=run.started_at
    )
    _record_stage_completed(
        session,
        run.id,
        ProcessingStage.UPLOAD,
        upload_started,
        summary={
            "filename": invoice.original_filename,
            "content_type": invoice.content_type,
            "size_bytes": invoice.file_size,
            "sha256": invoice.content_sha256,
        },
        timestamp=run.started_at,
    )
    session.commit()

    state.stage = ProcessingStage.EXTRACTION
    started_at = _record_stage_started(session, run.id, ProcessingStage.EXTRACTION)
    session.commit()

    document: InvoiceDocument | None = invoice.document
    if document is None or document.content is None:
        raise ExtractionError("MISSING_DOCUMENT", "The uploaded invoice document is missing.")

    extraction = extractor(document.content, settings)
    apply_extraction_to_invoice(session, invoice, extraction)
    run.extraction_data = extraction.to_storage_dict()
    _record_stage_completed(
        session,
        run.id,
        ProcessingStage.EXTRACTION,
        started_at,
        summary={
            "method": extraction.method,
            "page_count": extraction.page_count,
            "ocr_used": extraction.ocr_used,
            "ocr_pages": list(extraction.ocr_pages),
            "llm_used": extraction.llm_used,
            "line_items_count": len(extraction.line_items),
            "warnings": list(extraction.warnings),
        },
    )
    session.commit()

    state.stage = ProcessingStage.VALIDATION
    started_at = _record_stage_started(session, run.id, ProcessingStage.VALIDATION)
    session.commit()

    validation: ValidationResult = validate_invoice(extraction, settings)
    _persist_findings(session, run.id, validation.findings)
    _record_stage_completed(
        session,
        run.id,
        ProcessingStage.VALIDATION,
        started_at,
        findings=validation.findings,
        summary={"arithmetic": validation.arithmetic},
    )
    session.commit()

    acquire_advisory_lock(session, f"invoice:{invoice.id}")
    acquire_advisory_lock(session, f"file:{invoice.content_sha256}")

    state.stage = ProcessingStage.VENDOR_VERIFICATION
    started_at = _record_stage_started(session, run.id, ProcessingStage.VENDOR_VERIFICATION)
    vendors = list(session.scalars(select(Vendor).order_by(Vendor.id)))
    vendor_result = verify_vendor(extraction, vendors, settings)
    if vendor_result.vendor is not None:
        acquire_advisory_lock(session, f"vendor:{vendor_result.vendor.id}")
    _persist_findings(session, run.id, vendor_result.findings)
    _record_stage_completed(
        session,
        run.id,
        ProcessingStage.VENDOR_VERIFICATION,
        started_at,
        findings=vendor_result.findings,
        summary={"result": vendor_result.details},
    )

    state.stage = ProcessingStage.PO_MATCHING
    started_at = _record_stage_started(session, run.id, ProcessingStage.PO_MATCHING)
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
    _persist_findings(session, run.id, po_result.findings)
    _record_stage_completed(
        session,
        run.id,
        ProcessingStage.PO_MATCHING,
        started_at,
        findings=po_result.findings,
        summary={"result": po_result.details},
    )

    state.stage = ProcessingStage.DUPLICATE_DETECTION
    started_at = _record_stage_started(session, run.id, ProcessingStage.DUPLICATE_DETECTION)
    candidate_stmt = (
        select(Invoice)
        .options(selectinload(Invoice.runs))
        .where(
            Invoice.id != invoice.id,
            Invoice.status.in_(
                (
                    InvoiceStatus.APPROVED,
                    InvoiceStatus.NEEDS_REVIEW,
                    InvoiceStatus.REJECTED,
                )
            ),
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
    run.duplicate_data = duplicate_result.details
    _persist_findings(session, run.id, duplicate_result.findings)
    _record_stage_completed(
        session,
        run.id,
        ProcessingStage.DUPLICATE_DETECTION,
        started_at,
        findings=duplicate_result.findings,
        summary={
            "exact_duplicate": duplicate_result.exact_duplicate,
            "potential_duplicate": duplicate_result.potential_duplicate,
            "exact_matches": len(duplicate_result.details.get("exact_matches", [])),
            "fuzzy_matches": len(duplicate_result.details.get("fuzzy_matches", [])),
        },
    )

    state.stage = ProcessingStage.RECONCILIATION
    started_at = _record_stage_started(session, run.id, ProcessingStage.RECONCILIATION)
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
    run.reconciliation_data = reconciliation_result.details
    _persist_findings(session, run.id, reconciliation_result.findings)
    _record_stage_completed(
        session,
        run.id,
        ProcessingStage.RECONCILIATION,
        started_at,
        findings=reconciliation_result.findings,
        summary={
            "reconciled": reconciliation_result.reconciled,
            "status": reconciliation_result.details.get("status"),
            "balance_band": reconciliation_result.details.get("balance", {}).get("band"),
            "tax_band": reconciliation_result.details.get("tax", {}).get("band"),
        },
    )

    state.stage = ProcessingStage.DECISION
    started_at = _record_stage_started(session, run.id, ProcessingStage.DECISION)
    final_stage_findings = [
        *vendor_result.findings,
        *po_result.findings,
        *duplicate_result.findings,
        *reconciliation_result.findings,
    ]
    all_findings = [*validation.findings, *final_stage_findings]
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

    invoice.vendor_id = vendor_result.vendor.id if vendor_result.vendor is not None else None
    invoice.purchase_order_id = purchase_order.id if purchase_order is not None else None
    invoice.status = DECISION_TO_INVOICE_STATUS[decision_result.decision]
    if decision_result.decision == Decision.APPROVED:
        if purchase_order is None:
            raise ValueError("Approved invoice does not have a matched purchase order.")
        add_consumption(
            session,
            run,
            invoice,
            purchase_order,
            extraction,
            reconciliation_result,
        )

    run.decision = decision_result.decision
    run.decision_reason = decision_result.reason
    run.next_action = decision_result.next_action
    run.explanation = decision_result.explanation

    completed_at = _record_stage_completed(
        session,
        run.id,
        ProcessingStage.DECISION,
        started_at,
        findings=final_stage_findings,
        summary={
            "decision": decision_result.decision.value,
            "reason": decision_result.reason,
            "summary": decision_result.explanation.get("summary"),
        },
    )
    invoice.decided_at = completed_at
    run.status = RunStatus.COMPLETED
    run.completed_at = completed_at
    _add_audit(
        session,
        run.id,
        ProcessingStage.DECISION,
        RUN_COMPLETED,
        details={
            "status": RunStatus.COMPLETED.value,
            "decision": decision_result.decision.value,
            "next_action": decision_result.next_action,
        },
        timestamp=completed_at,
    )
    session.commit()

    return ProcessingOutcome(
        run_id=run.id,
        invoice_id=run.invoice_id,
        status=RunStatus.COMPLETED,
        decision=run.decision,
        reason=run.decision_reason,
    )


def _mark_failed(
    session_factory: sessionmaker,
    run_id: int,
    stage: ProcessingStage,
    exc: Exception,
) -> ProcessingOutcome:
    with session_factory() as session:
        run = session.scalar(
            select(ProcessingRun)
            .options(selectinload(ProcessingRun.invoice))
            .where(ProcessingRun.id == run_id)
        )
        if run is None:
            raise NotFoundError("RUN_NOT_FOUND", f"Processing run {run_id} was not found.")
        if run.status == RunStatus.COMPLETED:
            return _outcome_from_run(run)

        invoice = run.invoice
        failed_at = utcnow()
        error_code = getattr(exc, "code", None) or "PROCESSING_ERROR"
        message = getattr(exc, "message", None) or str(exc) or type(exc).__name__
        failure_details = {
            "error_code": error_code,
            "error_type": type(exc).__name__,
            "message": message,
            "failed_at": failed_at.isoformat(),
        }
        raw_details = getattr(exc, "details", None)
        if raw_details is not None:
            failure_details["error_details"] = raw_details

        failure_finding = make_finding(
            stage,
            f"{stage.value.upper()}_FAILED",
            FindingPolicy.HARD_REJECT,
            f"Processing failed during {stage.value.replace('_', ' ')}: {message}",
            details={"error_code": error_code, "error_type": type(exc).__name__},
        )
        session.add(_finding_row(run.id, failure_finding))

        run.status = RunStatus.FAILED
        run.completed_at = failed_at
        run.decision = None
        run.decision_reason = message
        run.next_action = (
            "No approval was granted. Retry processing after correcting the underlying issue."
        )
        invoice.status = InvoiceStatus.FAILED

        _add_audit(
            session,
            run.id,
            stage,
            STAGE_FAILED,
            details=failure_details,
            timestamp=failed_at,
        )
        session.commit()
        return _outcome_from_run(run)


def process_run(
    run_id: int,
    *,
    session_factory: sessionmaker | None = None,
    settings: Settings | None = None,
    extractor: Extractor | None = None,
) -> ProcessingOutcome:
    if session_factory is None:
        from app.database.connection import SessionLocal

        factory = SessionLocal
    else:
        factory = session_factory
    settings = settings or get_settings()
    extract = extractor or _default_extractor
    state = _RunState()

    try:
        with factory() as session:
            run = _load_run(session, run_id)
            if run is None:
                raise NotFoundError("RUN_NOT_FOUND", f"Processing run {run_id} was not found.")
            return _execute(session, run, run.invoice, settings, extract, state)
    except NotFoundError:
        raise
    except Exception as exc:
        logger.exception("Processing run %s failed during %s", run_id, state.stage.value)
        try:
            return _mark_failed(factory, run_id, state.stage, exc)
        except Exception:
            logger.exception("Could not persist failure state for processing run %s", run_id)
            raise exc from None


__all__ = [
    "ProcessingOutcome",
    "acquire_advisory_lock",
    "add_consumption",
    "apply_extraction_to_invoice",
    "build_decision_values",
    "load_consumption_maps",
    "process_run",
]
