from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, ForeignKey, JSON, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.enums import ConsumptionSource, str_enum

JSONType = JSON().with_variant(JSONB(), "postgresql")


class POConsumption(Base):
    __tablename__ = "po_consumptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_order_id: Mapped[int] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    processing_run_id: Mapped[int] = mapped_column(
        ForeignKey("processing_runs.id", ondelete="CASCADE"), nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    source: Mapped[ConsumptionSource] = mapped_column(
        str_enum(ConsumptionSource, "consumption_source"),
        nullable=False,
        default=ConsumptionSource.AUTO,
        server_default=ConsumptionSource.AUTO.value,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    purchase_order: Mapped["PurchaseOrder"] = relationship(back_populates="consumptions")
    invoice: Mapped["Invoice"] = relationship(back_populates="consumptions")
    lines: Mapped[list["POItemConsumption"]] = relationship(
        back_populates="consumption", cascade="all, delete-orphan"
    )


class POItemConsumption(Base):
    __tablename__ = "po_item_consumptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    consumption_id: Mapped[int] = mapped_column(
        ForeignKey("po_consumptions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    po_item_id: Mapped[int] = mapped_column(
        ForeignKey("purchase_order_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)

    consumption: Mapped["POConsumption"] = relationship(back_populates="lines")
    po_item: Mapped["PurchaseOrderItem"] = relationship()
