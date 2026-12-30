from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_api_settings, get_db
from app.api.schemas import PurchaseOrderCreate
from app.api.serializers import purchase_order_detail, purchase_order_summary
from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError, ValidationAppError
from app.models import (
    POConsumption,
    POItemConsumption,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderStatus,
    Vendor,
)
from app.services.normalization import (
    normalize_currency,
    normalize_reference,
    quantize_money,
    quantize_price,
    quantize_qty,
    to_decimal,
)
from app.services.results import jsonable

router = APIRouter(tags=["purchase-orders"])


def _consumed_by_po(session: Session) -> dict[int, Decimal]:
    rows = session.execute(
        select(POConsumption.purchase_order_id, func.sum(POConsumption.amount)).group_by(
            POConsumption.purchase_order_id
        )
    ).all()
    return {
        po_id: (to_decimal(amount) or Decimal("0"))
        for po_id, amount in rows
    }


def _load_po_detail(session: Session, po_id: int) -> PurchaseOrder | None:
    return session.scalar(
        select(PurchaseOrder)
        .options(
            selectinload(PurchaseOrder.vendor),
            selectinload(PurchaseOrder.items),
            selectinload(PurchaseOrder.consumptions).selectinload(POConsumption.invoice),
            selectinload(PurchaseOrder.consumptions).selectinload(POConsumption.lines),
        )
        .where(PurchaseOrder.id == po_id)
    )


def _po_detail_payload(session: Session, po_id: int) -> dict:
    purchase_order = _load_po_detail(session, po_id)
    if purchase_order is None:
        raise NotFoundError(
            "PURCHASE_ORDER_NOT_FOUND", f"Purchase order {po_id} was not found."
        )
    item_rows = session.execute(
        select(
            POItemConsumption.po_item_id,
            func.sum(POItemConsumption.quantity),
            func.sum(POItemConsumption.amount),
        )
        .join(POConsumption, POConsumption.id == POItemConsumption.consumption_id)
        .where(POConsumption.purchase_order_id == purchase_order.id)
        .group_by(POItemConsumption.po_item_id)
    ).all()
    item_consumption: dict[int, dict[str, Decimal]] = {}
    for item_id, quantity, amount in item_rows:
        item_consumption[item_id] = {
            "quantity": to_decimal(quantity) or Decimal("0"),
            "amount": to_decimal(amount) or Decimal("0"),
        }
    consumed = sum(
        (to_decimal(consumption.amount) or Decimal("0"))
        for consumption in purchase_order.consumptions
    )
    return purchase_order_detail(
        purchase_order,
        consumed_amount=consumed,
        item_consumption=item_consumption,
    )


@router.get("/purchase-orders")
def list_purchase_orders(
    vendor_id: int | None = Query(default=None, gt=0),
    status: PurchaseOrderStatus | None = Query(default=None),
    session: Session = Depends(get_db),
) -> dict:
    """List purchase orders with current cumulative consumption and remaining balances."""
    filters = []
    if vendor_id is not None:
        filters.append(PurchaseOrder.vendor_id == vendor_id)
    if status is not None:
        filters.append(PurchaseOrder.status == status)
    consumed_map = _consumed_by_po(session)
    purchase_orders = list(
        session.scalars(
            select(PurchaseOrder)
            .options(
                selectinload(PurchaseOrder.vendor),
                selectinload(PurchaseOrder.items),
            )
            .where(*filters)
            .order_by(PurchaseOrder.id)
        )
    )
    return jsonable(
        {
            "items": [
                purchase_order_summary(
                    purchase_order,
                    consumed_amount=consumed_map.get(purchase_order.id, Decimal("0")),
                )
                for purchase_order in purchase_orders
            ],
            "total": len(purchase_orders),
        }
    )


@router.get("/purchase-orders/{po_id}")
def get_purchase_order(po_id: int, session: Session = Depends(get_db)) -> dict:
    """Return PO details, line items, associated vendor, and consumption history."""
    return _po_detail_payload(session, po_id)


@router.post("/purchase-orders", status_code=201)
def create_purchase_order(
    payload: PurchaseOrderCreate,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_api_settings),
) -> dict:
    """Create an approved purchase order with validated line items and totals."""
    currency = normalize_currency(payload.currency)
    if currency is None or currency not in settings.supported_currency_set:
        raise ValidationAppError(
            "UNSUPPORTED_CURRENCY",
            f"Currency {payload.currency} is not supported.",
            details={"supported": sorted(settings.supported_currency_set)},
        )
    normalized_po = normalize_reference(payload.po_number)
    if not normalized_po:
        raise ValidationAppError("INVALID_PO_NUMBER", "The PO number is not usable.")
    vendor = session.get(Vendor, payload.vendor_id)
    if vendor is None:
        raise NotFoundError("VENDOR_NOT_FOUND", f"Vendor {payload.vendor_id} was not found.")
    if session.scalar(
        select(PurchaseOrder.id).where(PurchaseOrder.normalized_po_number == normalized_po)
    ):
        raise ConflictError(
            "PO_NUMBER_EXISTS",
            f"Purchase order {payload.po_number} already exists.",
        )

    tolerance = (
        payload.tolerance_percentage
        if payload.tolerance_percentage is not None
        else settings.default_po_tolerance_pct
    )
    item_rows: list[dict] = []
    for index, item in enumerate(payload.items, start=1):
        computed_total = quantize_money(item.quantity * item.unit_price)
        if item.total_amount is not None:
            supplied_total = quantize_money(item.total_amount)
            if abs(item.total_amount - computed_total) > settings.rounding_tolerance:
                raise ValidationAppError(
                    "PO_ITEM_TOTAL_MISMATCH",
                    f"Line {index} total does not match quantity times unit price.",
                    details={
                        "line_number": index,
                        "quantity": item.quantity,
                        "unit_price": item.unit_price,
                        "expected_total": computed_total,
                        "provided_total": item.total_amount,
                    },
                )
            line_total = supplied_total
        else:
            line_total = computed_total
        item_rows.append(
            {
                "line_number": index,
                "description": item.description,
                "quantity": quantize_qty(item.quantity),
                "unit_price": quantize_price(item.unit_price),
                "total_amount": line_total,
            }
        )

    computed_subtotal = quantize_money(
        sum((row["total_amount"] for row in item_rows), Decimal("0"))
    )
    if payload.subtotal is not None:
        subtotal = quantize_money(payload.subtotal)
        if abs(subtotal - computed_subtotal) > settings.rounding_tolerance:
            raise ValidationAppError(
                "PO_SUBTOTAL_MISMATCH",
                "The PO subtotal does not match the sum of its line items.",
                details={"expected_subtotal": computed_subtotal, "provided_subtotal": subtotal},
            )
    else:
        subtotal = computed_subtotal
    tax_amount = (
        quantize_money(payload.tax_amount)
        if payload.tax_amount is not None
        else Decimal("0.00")
    )
    expected_total = subtotal + tax_amount
    if payload.total_amount is not None:
        total_amount = quantize_money(payload.total_amount)
        if abs(total_amount - expected_total) > settings.rounding_tolerance:
            raise ValidationAppError(
                "PO_TOTAL_MISMATCH",
                "The PO total does not match subtotal plus tax.",
                details={"expected_total": expected_total, "provided_total": total_amount},
            )
    else:
        total_amount = expected_total

    purchase_order = PurchaseOrder(
        po_number=payload.po_number.strip(),
        normalized_po_number=normalized_po,
        vendor_id=vendor.id,
        subtotal=subtotal,
        tax_amount=tax_amount,
        total_amount=total_amount,
        currency=currency,
        status=payload.status,
        tolerance_percentage=tolerance,
        items=[
            PurchaseOrderItem(
                line_number=row["line_number"],
                description=row["description"],
                quantity=row["quantity"],
                unit_price=row["unit_price"],
                total_amount=row["total_amount"],
            )
            for row in item_rows
        ],
    )
    session.add(purchase_order)
    session.commit()
    session.expire_all()
    return _po_detail_payload(session, purchase_order.id)
