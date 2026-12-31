from __future__ import annotations

import hmac
from typing import Literal

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api.deps import get_api_settings, get_db
from app.core.config import Settings
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.models import (
    AuditLog,
    Finding,
    Invoice,
    InvoiceDocument,
    InvoiceLineItem,
    POConsumption,
    POItemConsumption,
    ProcessingRun,
    PurchaseOrder,
    PurchaseOrderItem,
    ReviewDecision,
    RunStatus,
    Vendor,
)
from app.services.results import jsonable

router = APIRouter(tags=["demo"])

RESET_TABLES_SQL = """
TRUNCATE TABLE
  po_item_consumptions,
  po_consumptions,
  review_decisions,
  audit_logs,
  findings,
  processing_runs,
  invoice_line_items,
  invoice_documents,
  invoices
RESTART IDENTITY CASCADE
"""


class DemoResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: Literal["RESET"]


def _count(session: Session, model: object) -> int:
    return int(session.scalar(select(func.count()).select_from(model)) or 0)


@router.post("/demo/reset")
def reset_demo_data(
    payload: DemoResetRequest,
    x_demo_reset_token: str | None = Header(default=None, alias="X-Demo-Reset-Token"),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_api_settings),
) -> dict:
    """Clear invoice/demo data while preserving seeded vendors and purchase orders."""
    if not settings.allow_demo_reset:
        raise NotFoundError("DEMO_RESET_DISABLED", "Demo reset is not enabled on this server.")

    configured = (settings.demo_reset_token or "").strip()
    if not configured:
        raise ConflictError(
            "DEMO_RESET_NOT_CONFIGURED",
            "Demo reset is enabled but DEMO_RESET_TOKEN is not configured.",
        )

    provided = (x_demo_reset_token or "").strip()
    if not provided or not hmac.compare_digest(provided, configured):
        raise ForbiddenError("INVALID_DEMO_RESET_TOKEN", "The demo reset password is incorrect.")

    running_runs = int(
        session.scalar(
            select(func.count(ProcessingRun.id)).where(ProcessingRun.status == RunStatus.RUNNING)
        )
        or 0
    )
    if running_runs:
        raise ConflictError(
            "DEMO_RESET_IN_PROGRESS",
            "Wait for active processing runs to finish before clearing demo data.",
            details={"running_runs": running_runs},
        )

    cleared = {
        "invoices": _count(session, Invoice),
        "invoice_documents": _count(session, InvoiceDocument),
        "invoice_line_items": _count(session, InvoiceLineItem),
        "processing_runs": _count(session, ProcessingRun),
        "findings": _count(session, Finding),
        "audit_logs": _count(session, AuditLog),
        "review_decisions": _count(session, ReviewDecision),
        "po_consumptions": _count(session, POConsumption),
        "po_item_consumptions": _count(session, POItemConsumption),
    }
    preserved = {
        "vendors": _count(session, Vendor),
        "purchase_orders": _count(session, PurchaseOrder),
        "purchase_order_items": _count(session, PurchaseOrderItem),
    }

    try:
        session.execute(text(RESET_TABLES_SQL))
        session.commit()
    except Exception:
        session.rollback()
        raise

    return jsonable(
        {
            "status": "reset",
            "confirmed": payload.confirm,
            "cleared": cleared,
            "preserved": preserved,
        }
    )
