from __future__ import annotations

from decimal import Decimal
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_api_settings, get_db, session_factory_for
from app.api.schemas import ReviewRequest
from app.api.serializers import (
    invoice_detail,
    invoice_summary,
    review_dict,
    run_detail,
    run_summary,
)
from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError
from app.models import (
    Decision,
    Invoice,
    InvoiceDocument,
    InvoiceStatus,
    POConsumption,
    ProcessingRun,
    PurchaseOrder,
    RunStatus,
    RunTrigger,
)
from app.services.results import jsonable
from app.services.review import submit_review
from app.services.uploads import validate_pdf_upload
from app.services.workflow import load_consumption_maps, process_run

router = APIRouter(tags=["invoices"])

DECIDED_STATUSES = {
    InvoiceStatus.APPROVED,
    InvoiceStatus.NEEDS_REVIEW,
    InvoiceStatus.REJECTED,
}
ACTIVE_RUN_STATUSES = {RunStatus.QUEUED, RunStatus.RUNNING}


def _summary_options():
    return (
        selectinload(Invoice.document),
        selectinload(Invoice.vendor),
        selectinload(Invoice.purchase_order),
        selectinload(Invoice.runs),
    )


def _load_invoice_summary(session: Session, invoice_id: int) -> Invoice | None:
    return session.scalar(
        select(Invoice).options(*_summary_options()).where(Invoice.id == invoice_id)
    )


def _load_invoice_detail(session: Session, invoice_id: int) -> Invoice | None:
    return session.scalar(
        select(Invoice)
        .options(
            selectinload(Invoice.document),
            selectinload(Invoice.vendor),
            selectinload(Invoice.purchase_order).selectinload(PurchaseOrder.vendor),
            selectinload(Invoice.purchase_order).selectinload(PurchaseOrder.items),
            selectinload(Invoice.line_items),
            selectinload(Invoice.runs).selectinload(ProcessingRun.findings),
            selectinload(Invoice.runs).selectinload(ProcessingRun.audit_logs),
            selectinload(Invoice.review_decisions),
            selectinload(Invoice.consumptions).selectinload(POConsumption.lines),
        )
        .where(Invoice.id == invoice_id)
    )


def _load_run(session: Session, run_id: int) -> ProcessingRun | None:
    return session.scalar(
        select(ProcessingRun)
        .options(
            selectinload(ProcessingRun.findings),
            selectinload(ProcessingRun.audit_logs),
        )
        .where(ProcessingRun.id == run_id)
    )


@router.post("/invoices/upload", status_code=201)
async def upload_invoice(
    file: UploadFile = File(...),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_api_settings),
) -> dict:
    """Validate and store a PDF invoice and queue its first processing run."""
    try:
        content = await file.read(settings.max_upload_bytes + 1)
    finally:
        await file.close()

    upload = validate_pdf_upload(
        filename=file.filename,
        content_type=file.content_type,
        content=content,
        settings=settings,
    )
    invoice = Invoice(
        original_filename=upload.filename,
        content_type=upload.content_type,
        content_sha256=upload.sha256,
        file_size=upload.size_bytes,
        status=InvoiceStatus.UPLOADED,
        document=InvoiceDocument(
            filename=upload.filename,
            content_type=upload.content_type,
            size_bytes=upload.size_bytes,
            sha256=upload.sha256,
            content=upload.content,
        ),
    )
    session.add(invoice)
    session.flush()
    invoice.file_path = f"/api/invoices/{invoice.id}/document"
    run = ProcessingRun(
        invoice_id=invoice.id,
        attempt=1,
        trigger=RunTrigger.AUTO,
        status=RunStatus.QUEUED,
    )
    session.add(run)
    session.commit()

    stored = _load_invoice_summary(session, invoice.id)
    assert stored is not None
    return jsonable(
        {
            "message": "Invoice uploaded and queued for processing.",
            "invoice": invoice_summary(stored),
            "run": run_summary(stored.runs[-1]),
        }
    )


@router.post("/invoices/{invoice_id}/process", status_code=202)
def process_invoice(
    invoice_id: int,
    background_tasks: BackgroundTasks,
    response: Response,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_api_settings),
) -> dict:
    """Start or retry processing for an invoice, using its queued run when present."""
    invoice = session.scalar(
        select(Invoice).options(selectinload(Invoice.runs)).where(Invoice.id == invoice_id)
    )
    if invoice is None:
        raise NotFoundError("INVOICE_NOT_FOUND", f"Invoice {invoice_id} was not found.")

    runs = sorted(invoice.runs, key=lambda item: item.id or 0)
    active = next(
        (run for run in reversed(runs) if run.status in ACTIVE_RUN_STATUSES),
        None,
    )
    if active is not None:
        if active.status == RunStatus.RUNNING:
            raise ConflictError(
                "RUN_ALREADY_IN_PROGRESS",
                "This invoice is already being processed.",
                details={"run_id": active.id},
            )
        run = active
    else:
        if invoice.status in DECIDED_STATUSES:
            raise ConflictError(
                "INVOICE_ALREADY_DECIDED",
                "A decided invoice cannot be processed again; use the review workflow for corrections.",
                details={"status": invoice.status.value},
            )
        run = ProcessingRun(
            invoice_id=invoice.id,
            attempt=max((item.attempt for item in runs), default=0) + 1,
            trigger=RunTrigger.RETRY if runs else RunTrigger.AUTO,
            status=RunStatus.QUEUED,
        )
        session.add(run)
        session.commit()
        session.refresh(run)

    factory = session_factory_for(session)
    if settings.sync_processing:
        process_run(run.id, session_factory=factory, settings=settings)
        response.status_code = 200
        session.expire_all()
        fresh = _load_run(session, run.id)
        assert fresh is not None
        return jsonable(
            {
                "invoice_id": invoice_id,
                "synchronous": True,
                "run": run_detail(fresh),
            }
        )

    payload = jsonable(
        {
            "invoice_id": invoice_id,
            "synchronous": False,
            "run": run_detail(run),
        }
    )
    background_tasks.add_task(
        process_run,
        run.id,
        session_factory=factory,
        settings=settings,
    )
    return payload


@router.get("/invoices")
def list_invoices(
    status: InvoiceStatus | None = Query(default=None),
    vendor_id: int | None = Query(default=None, gt=0),
    purchase_order_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> dict:
    """List invoices with optional status/vendor/PO filters."""
    filters = []
    if status is not None:
        filters.append(Invoice.status == status)
    if vendor_id is not None:
        filters.append(Invoice.vendor_id == vendor_id)
    if purchase_order_id is not None:
        filters.append(Invoice.purchase_order_id == purchase_order_id)

    total = session.scalar(select(func.count(Invoice.id)).where(*filters)) or 0
    invoices = list(
        session.scalars(
            select(Invoice)
            .options(*_summary_options())
            .where(*filters)
            .order_by(Invoice.created_at.desc(), Invoice.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return jsonable(
        {
            "items": [invoice_summary(invoice) for invoice in invoices],
            "total": total,
            "limit": limit,
            "offset": offset,
        }
    )


@router.get("/invoices/{invoice_id}")
def get_invoice(
    invoice_id: int,
    session: Session = Depends(get_db),
) -> dict:
    """Return complete invoice details, latest processing run, findings, and review history."""
    invoice = _load_invoice_detail(session, invoice_id)
    if invoice is None:
        raise NotFoundError("INVOICE_NOT_FOUND", f"Invoice {invoice_id} was not found.")
    consumed: Decimal | None = None
    if invoice.purchase_order_id is not None:
        consumed_by_po, _ = load_consumption_maps(session)
        consumed = consumed_by_po.get(invoice.purchase_order_id, Decimal("0"))
    return invoice_detail(invoice, po_consumed_amount=consumed)


@router.get("/invoices/{invoice_id}/document")
def get_invoice_document(
    invoice_id: int,
    session: Session = Depends(get_db),
) -> Response:
    """Stream the original uploaded PDF."""
    invoice = session.scalar(
        select(Invoice)
        .options(selectinload(Invoice.document))
        .where(Invoice.id == invoice_id)
    )
    if invoice is None:
        raise NotFoundError("INVOICE_NOT_FOUND", f"Invoice {invoice_id} was not found.")
    if invoice.document is None:
        raise NotFoundError(
            "INVOICE_DOCUMENT_NOT_FOUND",
            f"Invoice {invoice_id} has no stored document.",
        )
    document = invoice.document
    return Response(
        content=bytes(document.content),
        media_type=document.content_type or "application/pdf",
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(document.filename)}",
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/invoices/{invoice_id}/review")
def review_invoice(
    invoice_id: int,
    payload: ReviewRequest,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_api_settings),
) -> dict:
    """Submit a human approval or rejection with an audited reason and optional corrections."""
    review = submit_review(
        session,
        invoice_id,
        reviewer_name=payload.reviewer_name,
        decision=Decision(payload.decision),
        reason=payload.reason,
        corrections=payload.corrections,
        settings=settings,
    )
    review_payload = review_dict(review)
    session.expire_all()
    invoice = _load_invoice_summary(session, invoice_id)
    assert invoice is not None
    return jsonable({"review": review_payload, "invoice": invoice_summary(invoice)})
