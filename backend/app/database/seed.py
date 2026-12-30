from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import SessionLocal
from app.models import (
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderStatus,
    Vendor,
    VendorStatus,
)
from app.services.normalization import (
    normalize_reference,
    normalize_tax_id,
    normalize_vendor_name,
    quantize_money,
)


@dataclass(frozen=True)
class VendorSeed:
    name: str
    tax_id: str
    registration_number: str
    status: VendorStatus


@dataclass(frozen=True)
class POItemSeed:
    description: str
    quantity: Decimal
    unit_price: Decimal


@dataclass(frozen=True)
class POSeed:
    po_number: str
    vendor_name: str
    currency: str
    tax_rate_pct: Decimal
    tolerance_pct: Decimal
    status: PurchaseOrderStatus
    items: tuple[POItemSeed, ...]


VENDOR_SEEDS: tuple[VendorSeed, ...] = (
    VendorSeed(
        name="Sunrise Office Supplies Pvt Ltd",
        tax_id="27AABCS1234F1Z5",
        registration_number="U74999MH2020PTC123456",
        status=VendorStatus.APPROVED,
    ),
    VendorSeed(
        name="Horizon Industrial Components Ltd",
        tax_id="27AABCH5678K1Z2",
        registration_number="U29253MH2018PLC654321",
        status=VendorStatus.APPROVED,
    ),
    VendorSeed(
        name="QuickFix Traders",
        tax_id="07AAQCF9012L1Z8",
        registration_number="U51909DL2019PTC901234",
        status=VendorStatus.PENDING,
    ),
    VendorSeed(
        name="Apex Facility Services LLP",
        tax_id="29AAEFA3456M1Z1",
        registration_number="AAB-1234",
        status=VendorStatus.APPROVED,
    ),
    VendorSeed(
        name="Legacy Print Solutions",
        tax_id="33AABCL7777P1Z9",
        registration_number="U22222TN2015PTC111111",
        status=VendorStatus.SUSPENDED,
    ),
)

PO_SEEDS: tuple[POSeed, ...] = (
    POSeed(
        po_number="PO-2026-001",
        vendor_name="Sunrise Office Supplies Pvt Ltd",
        currency="INR",
        tax_rate_pct=Decimal("18"),
        tolerance_pct=Decimal("2.00"),
        status=PurchaseOrderStatus.APPROVED,
        items=(
            POItemSeed("A4 Copy Paper (80 GSM)", Decimal("100"), Decimal("250")),
            POItemSeed("Black Gel Pens (Pack of 10)", Decimal("50"), Decimal("120")),
        ),
    ),
    POSeed(
        po_number="PO-2026-002",
        vendor_name="Horizon Industrial Components Ltd",
        currency="INR",
        tax_rate_pct=Decimal("18"),
        tolerance_pct=Decimal("2.00"),
        status=PurchaseOrderStatus.APPROVED,
        items=(
            POItemSeed("Industrial Bearing 6204", Decimal("40"), Decimal("1250")),
            POItemSeed("Hydraulic Hose 1/2 inch", Decimal("20"), Decimal("1500")),
        ),
    ),
    POSeed(
        po_number="PO-2026-100",
        vendor_name="Sunrise Office Supplies Pvt Ltd",
        currency="INR",
        tax_rate_pct=Decimal("0"),
        tolerance_pct=Decimal("2.00"),
        status=PurchaseOrderStatus.APPROVED,
        items=(POItemSeed("Annual Maintenance Services", Decimal("100"), Decimal("1000")),),
    ),
    POSeed(
        po_number="PO-2026-004",
        vendor_name="Apex Facility Services LLP",
        currency="INR",
        tax_rate_pct=Decimal("18"),
        tolerance_pct=Decimal("2.00"),
        status=PurchaseOrderStatus.APPROVED,
        items=(POItemSeed("Office Cleaning - December 2026", Decimal("1"), Decimal("45000")),),
    ),
    POSeed(
        po_number="PO-2026-006",
        vendor_name="QuickFix Traders",
        currency="INR",
        tax_rate_pct=Decimal("18"),
        tolerance_pct=Decimal("2.00"),
        status=PurchaseOrderStatus.APPROVED,
        items=(POItemSeed("Cleaning Consumables", Decimal("10"), Decimal("1000")),),
    ),
    POSeed(
        po_number="PO-2026-007",
        vendor_name="Horizon Industrial Components Ltd",
        currency="INR",
        tax_rate_pct=Decimal("18"),
        tolerance_pct=Decimal("2.00"),
        status=PurchaseOrderStatus.CLOSED,
        items=(POItemSeed("Safety Gloves (Pack of 12)", Decimal("20"), Decimal("600")),),
    ),
)


def seed_database(session: Session | None = None) -> dict[str, int]:
    own_session = session is None
    db = session or SessionLocal()
    created = {"vendors": 0, "purchase_orders": 0, "items": 0}
    try:
        vendors_by_name: dict[str, Vendor] = {}
        for seed in VENDOR_SEEDS:
            normalized_tax = normalize_tax_id(seed.tax_id)
            vendor = db.scalar(
                select(Vendor).where(
                    (Vendor.normalized_tax_id == normalized_tax)
                    | (Vendor.normalized_name == normalize_vendor_name(seed.name))
                )
            )
            if vendor is None:
                vendor = Vendor(
                    name=seed.name,
                    normalized_name=normalize_vendor_name(seed.name),
                    registration_number=seed.registration_number,
                    tax_id=seed.tax_id,
                    normalized_tax_id=normalized_tax,
                    status=seed.status,
                )
                db.add(vendor)
                db.flush()
                created["vendors"] += 1
            vendors_by_name[seed.name] = vendor

        for seed in PO_SEEDS:
            normalized_po = normalize_reference(seed.po_number)
            if db.scalar(select(PurchaseOrder).where(PurchaseOrder.normalized_po_number == normalized_po)):
                continue
            vendor = vendors_by_name[seed.vendor_name]
            subtotal = quantize_money(
                sum((item.quantity * item.unit_price for item in seed.items), Decimal("0"))
            )
            tax = quantize_money(subtotal * seed.tax_rate_pct / Decimal("100"))
            total = subtotal + tax
            po = PurchaseOrder(
                po_number=seed.po_number,
                normalized_po_number=normalized_po,
                vendor_id=vendor.id,
                subtotal=subtotal,
                tax_amount=tax,
                total_amount=total,
                currency=seed.currency,
                status=seed.status,
                tolerance_percentage=seed.tolerance_pct,
            )
            db.add(po)
            db.flush()
            created["purchase_orders"] += 1
            for line_number, item in enumerate(seed.items, start=1):
                db.add(
                    PurchaseOrderItem(
                        purchase_order_id=po.id,
                        line_number=line_number,
                        description=item.description,
                        quantity=item.quantity,
                        unit_price=item.unit_price,
                        total_amount=quantize_money(item.quantity * item.unit_price),
                    )
                )
                created["items"] += 1
        db.commit()
        return created
    finally:
        if own_session:
            db.close()


if __name__ == "__main__":
    print(seed_database())
