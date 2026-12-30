from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.enums import VendorStatus, str_enum


class Vendor(Base):
    __tablename__ = "vendors"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    registration_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tax_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    normalized_tax_id: Mapped[str | None] = mapped_column(String(100), nullable=True, unique=True)
    status: Mapped[VendorStatus] = mapped_column(
        str_enum(VendorStatus, "vendor_status"),
        nullable=False,
        default=VendorStatus.PENDING,
        server_default=VendorStatus.PENDING.value,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    purchase_orders: Mapped[list["PurchaseOrder"]] = relationship(back_populates="vendor")
