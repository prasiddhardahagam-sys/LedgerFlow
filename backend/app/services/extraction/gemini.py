from __future__ import annotations

import json
import re
from decimal import Decimal
from typing import Any

import httpx

from app.models.enums import ExtractionSource

from .parser import parse_amount, parse_date_text
from .types import ExtractedInvoice, ExtractedLineItem, FieldValue

SYSTEM_PROMPT = """You extract accounts-payable invoice fields from OCR or text-layer invoice content.
Return only a JSON object. Never guess, invent, calculate, or infer values.
Use null for any field that is not clearly present in the supplied text.

JSON shape:
{
  "vendor_name": string|null,
  "vendor_tax_id": string|null,
  "invoice_number": string|null,
  "invoice_date": string|null,
  "due_date": string|null,
  "po_number": string|null,
  "currency": string|null,
  "subtotal": string|null,
  "tax_amount": string|null,
  "total_amount": string|null,
  "line_items": [
    {"description": string, "quantity": string|null, "unit_price": string|null, "total": string|null}
  ]
}

Rules:
- Copy invoice and purchase order references exactly as printed; do not normalize them.
- Amounts must be plain base-10 strings with no currency symbols or thousands separators.
- Dates must be ISO format YYYY-MM-DD when clearly readable, otherwise copy the printed date.
- Currency must be a three-letter ISO code such as INR, USD, EUR, or GBP when determinable from the text.
- Only put a PO number in po_number when it is explicitly printed as a purchase order reference.
- line_items must contain only rows actually present in the invoice table. Use [] if no table is readable.
"""


class LLMExtractionError(Exception):
    """Raised when the optional LLM extraction call fails or returns unusable output."""


def _as_text(value: Any, *, max_length: int = 300) -> str | None:
    if value is None or isinstance(value, (dict, list, bool)):
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    if not text or text.lower() in {"null", "none", "n/a", "na", "unknown"}:
        return None
    return text[:max_length]


def _as_decimal(value: Any) -> Decimal | None:
    text = _as_text(value)
    if text is None:
        return None
    return parse_amount(text)


def _as_date(value: Any):
    text = _as_text(value)
    if text is None:
        return None
    return parse_date_text(text)


class GeminiExtractor:
    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        timeout_seconds: float = 30.0,
        confidence: float = 0.80,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.confidence = confidence
        self.base_url = base_url.rstrip("/")

    def _field(self, value: Any) -> FieldValue:
        if value is None:
            return FieldValue.missing()
        return FieldValue.present(
            value,
            source=ExtractionSource.LLM,
            confidence=self.confidence,
            raw=str(value),
        )

    def _parse_payload(self, payload: Any, raw_text: str) -> ExtractedInvoice:
        if not isinstance(payload, dict):
            raise LLMExtractionError("Gemini returned a non-object JSON payload.")

        currency = _as_text(payload.get("currency"), max_length=8)
        if currency:
            currency = currency.upper()
            if not re.fullmatch(r"[A-Z]{3}", currency):
                currency = None

        invoice_date = _as_date(payload.get("invoice_date"))
        due_date = _as_date(payload.get("due_date"))

        invoice = ExtractedInvoice(
            vendor_name=self._field(_as_text(payload.get("vendor_name"), max_length=150)),
            vendor_tax_id=self._field(_as_text(payload.get("vendor_tax_id"), max_length=40)),
            invoice_number=self._field(_as_text(payload.get("invoice_number"), max_length=60)),
            invoice_date=self._field(invoice_date),
            due_date=self._field(due_date),
            po_number=self._field(_as_text(payload.get("po_number"), max_length=60)),
            currency=self._field(currency),
            subtotal=self._field(_as_decimal(payload.get("subtotal"))),
            tax_amount=self._field(_as_decimal(payload.get("tax_amount"))),
            total_amount=self._field(_as_decimal(payload.get("total_amount"))),
            raw_text=raw_text,
            method="llm",
            llm_used=True,
        )

        raw_items = payload.get("line_items")
        items: list[ExtractedLineItem] = []
        if isinstance(raw_items, list):
            for raw_item in raw_items:
                if not isinstance(raw_item, dict):
                    continue
                description = _as_text(raw_item.get("description"), max_length=300)
                quantity = _as_decimal(raw_item.get("quantity"))
                unit_price = _as_decimal(raw_item.get("unit_price"))
                total = _as_decimal(raw_item.get("total"))
                if description is None:
                    continue
                if quantity is None and unit_price is None and total is None:
                    continue
                items.append(
                    ExtractedLineItem(
                        description=description,
                        quantity=quantity,
                        unit_price=unit_price,
                        total=total,
                        source=ExtractionSource.LLM,
                        confidence=self.confidence,
                        raw=json.dumps(raw_item, default=str),
                    )
                )
        if items:
            invoice.line_items = items
            invoice.line_items_source = ExtractionSource.LLM
            invoice.line_items_confidence = self.confidence
            invoice.line_items_raw = json.dumps(raw_items, default=str)
        return invoice

    def extract(self, raw_text: str) -> ExtractedInvoice:
        if not self.api_key:
            raise LLMExtractionError("Gemini API key is not configured.")
        text = raw_text.strip()
        if not text:
            raise LLMExtractionError("No extracted text is available for LLM extraction.")
        text = text[:24000]

        url = f"{self.base_url}/models/{self.model}:generateContent"
        body = {
            "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": text}]}],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
                "maxOutputTokens": 2048,
            },
        }
        try:
            response = httpx.post(
                url,
                headers={
                    "x-goog-api-key": self.api_key,
                    "Content-Type": "application/json",
                },
                json=body,
                timeout=self.timeout_seconds,
            )
        except httpx.HTTPError as exc:
            raise LLMExtractionError("Gemini request failed due to a network error.") from exc

        if response.status_code >= 400:
            message = "Gemini request failed"
            try:
                error_payload = response.json()
                detail = error_payload.get("error", {}).get("message")
                if isinstance(detail, str) and detail:
                    message = f"Gemini request failed ({response.status_code}): {detail[:200]}"
                else:
                    message = f"Gemini request failed with HTTP {response.status_code}."
            except Exception:
                message = f"Gemini request failed with HTTP {response.status_code}."
            raise LLMExtractionError(message)

        try:
            data = response.json()
            candidate_text = data["candidates"][0]["content"]["parts"][0]["text"]
        except Exception as exc:
            raise LLMExtractionError("Gemini returned an unexpected response structure.") from exc

        if not isinstance(candidate_text, str) or not candidate_text.strip():
            raise LLMExtractionError("Gemini returned an empty response.")

        cleaned = candidate_text.strip()
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            payload = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise LLMExtractionError("Gemini returned malformed JSON.") from exc

        return self._parse_payload(payload, raw_text)
