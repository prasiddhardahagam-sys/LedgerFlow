from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ExtractionSource


class ExtractedLineItem(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    total: Decimal | None = None
    source: ExtractionSource = ExtractionSource.TEXT
    confidence: float | None = None
    raw: str | None = None


class FieldValue(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    value: Any | None = None
    source: ExtractionSource = ExtractionSource.NONE
    confidence: float | None = None
    raw: str | None = None

    @classmethod
    def missing(cls) -> FieldValue:
        return cls(value=None, source=ExtractionSource.NONE, confidence=None, raw=None)

    @classmethod
    def present(
        cls,
        value: Any,
        *,
        source: ExtractionSource,
        confidence: float,
        raw: str | None = None,
    ) -> FieldValue:
        return cls(value=value, source=source, confidence=confidence, raw=raw)


class ExtractedInvoice(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    vendor_name: FieldValue = Field(default_factory=FieldValue.missing)
    vendor_tax_id: FieldValue = Field(default_factory=FieldValue.missing)
    invoice_number: FieldValue = Field(default_factory=FieldValue.missing)
    invoice_date: FieldValue = Field(default_factory=FieldValue.missing)
    due_date: FieldValue = Field(default_factory=FieldValue.missing)
    po_number: FieldValue = Field(default_factory=FieldValue.missing)
    currency: FieldValue = Field(default_factory=FieldValue.missing)
    subtotal: FieldValue = Field(default_factory=FieldValue.missing)
    tax_amount: FieldValue = Field(default_factory=FieldValue.missing)
    total_amount: FieldValue = Field(default_factory=FieldValue.missing)

    line_items: list[ExtractedLineItem] = Field(default_factory=list)
    line_items_source: ExtractionSource = ExtractionSource.NONE
    line_items_confidence: float | None = None
    line_items_raw: str | None = None

    raw_text: str = ""
    method: str = "none"
    page_count: int = 0
    ocr_used: bool = False
    ocr_pages: list[int] = Field(default_factory=list)
    llm_used: bool = False
    warnings: list[str] = Field(default_factory=list)

    def field_map(self) -> dict[str, FieldValue]:
        return {
            "vendor_name": self.vendor_name,
            "vendor_tax_id": self.vendor_tax_id,
            "invoice_number": self.invoice_number,
            "invoice_date": self.invoice_date,
            "due_date": self.due_date,
            "po_number": self.po_number,
            "currency": self.currency,
            "subtotal": self.subtotal,
            "tax_amount": self.tax_amount,
            "total_amount": self.total_amount,
        }

    def to_storage_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def field_date(value: FieldValue | None) -> date | None:
    if value is None or value.value is None:
        return None
    if isinstance(value.value, date):
        return value.value
    return None


def field_decimal(value: FieldValue | None) -> Decimal | None:
    if value is None or value.value is None:
        return None
    if isinstance(value.value, Decimal):
        return value.value
    try:
        return Decimal(str(value.value))
    except Exception:
        return None


def field_str(value: FieldValue | None) -> str | None:
    if value is None or value.value is None:
        return None
    return str(value.value)


def restore_extraction(data: Mapping[str, Any]) -> ExtractedInvoice:
    """Restore an extracted invoice from persisted JSON, including typed field values."""
    invoice = ExtractedInvoice.model_validate(data)
    for name in ("invoice_date", "due_date"):
        field_value: FieldValue = getattr(invoice, name)
        if isinstance(field_value.value, str) and field_value.value:
            try:
                field_value.value = date.fromisoformat(field_value.value)
            except ValueError:
                pass
    for name in ("subtotal", "tax_amount", "total_amount"):
        field_value = getattr(invoice, name)
        if isinstance(field_value.value, str) and field_value.value:
            try:
                field_value.value = Decimal(field_value.value)
            except InvalidOperation:
                pass
    return invoice
