from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.serializers import vendor_dict
from app.models import PurchaseOrder, Vendor, VendorStatus
from app.services.results import jsonable

router = APIRouter(tags=["vendors"])


@router.get("/vendors")
def list_vendors(
    status: VendorStatus | None = Query(default=None),
    session: Session = Depends(get_db),
) -> dict:
    """List vendors with purchase-order counts."""
    filters = []
    if status is not None:
        filters.append(Vendor.status == status)
    rows = session.execute(
        select(Vendor, func.count(PurchaseOrder.id))
        .outerjoin(PurchaseOrder, PurchaseOrder.vendor_id == Vendor.id)
        .where(*filters)
        .group_by(Vendor.id)
        .order_by(Vendor.id)
    ).all()
    items = [
        vendor_dict(vendor, purchase_orders_count=count)
        for vendor, count in rows
    ]
    return jsonable({"items": items, "total": len(items)})
