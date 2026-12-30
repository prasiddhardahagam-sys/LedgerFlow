from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.enums import InvoiceStatus, str_enum


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        Index("ix_invoices_vendor_number", "vendor_id", "normalized_invoice_number"),
        Index(
            "uq_invoices_approved_vendor_number",
            "vendor_id",
            "normalized_invoice_number",
            unique=True,
            postgresql_where=text(
                "status = 'APPROVED' AND vendor_id IS NOT NULL AND normalized_invoice_number IS NOT NULL"
            ),
        ),
        Index(
            "uq_invoices_approved_sha",
            "content_sha256",
            unique=True,
            postgresql_where=text("status = 'APPROVED'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    vendor_name_raw: Mapped[str | None] = mapped_column(String(255), nullable=True)
    vendor_tax_id_raw: Mapped[str | None] = mapped_column(String(100), nullable=True)
    vendor_id: Mapped[int | None] = mapped_column(ForeignKey("vendors.id"), nullable=True, index=True)

    invoice_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    normalized_invoice_number: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    po_number_raw: Mapped[str | None] = mapped_column(String(120), nullable=True)
    po_number_normalized: Mapped[str | None] = mapped_column(String(120), nullable=True)
    purchase_order_id: Mapped[int | None] = mapped_column(
        ForeignKey("purchase_orders.id"), nullable=True, index=True
    )

    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    subtotal: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    tax_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    total_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)

    file_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False, default="application/pdf")
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)

    status: Mapped[InvoiceStatus] = mapped_column(
        str_enum(InvoiceStatus, "invoice_status"),
        nullable=False,
        default=InvoiceStatus.UPLOADED,
        server_default=InvoiceStatus.UPLOADED.value,
        index=True,
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow, server_default=func.now()
    )

    vendor: Mapped["Vendor | None"] = relationship()
    purchase_order: Mapped["PurchaseOrder | None"] = relationship()
    document: Mapped["InvoiceDocument | None"] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", uselist=False
    )
    line_items: Mapped[list["InvoiceLineItem"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="InvoiceLineItem.line_number",
    )
    runs: Mapped[list["ProcessingRun"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="ProcessingRun.id",
    )
    review_decisions: Mapped[list["ReviewDecision"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="ReviewDecision.id",
    )
    consumptions: Mapped[list["POConsumption"]] = relationship(back_populates="invoice")


class InvoiceDocument(Base):
    __tablename__ = "invoice_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False, default="application/pdf")
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    invoice: Mapped["Invoice"] = relationship(back_populates="document")


class InvoiceLineItem(Base):
    __tablename__ = "invoice_line_items"
    __table_args__ = (UniqueConstraint("invoice_id", "line_number", name="uq_invoice_line"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    line_number: Mapped[int] = mapped_column(nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    total_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)

    invoice: Mapped["Invoice"] = relationship(back_populates="line_items")
