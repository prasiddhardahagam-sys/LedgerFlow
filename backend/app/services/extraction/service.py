from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal
from typing import Any

from app.core.config import Settings, get_settings
from app.models.enums import ExtractionSource

from .gemini import GeminiExtractor, LLMExtractionError
from .parser import parse_invoice
from .pdf import extract_pages
from .types import ExtractedInvoice, FieldValue

logger = logging.getLogger(__name__)


def _same_value(deterministic: Any, llm: Any) -> bool:
    if isinstance(deterministic, Decimal) and isinstance(llm, Decimal):
        return abs(deterministic - llm) <= Decimal("0.01")
    if isinstance(deterministic, date) and isinstance(llm, date):
        return deterministic == llm
    if isinstance(deterministic, str) and isinstance(llm, str):
        normalize = lambda value: " ".join(value.split()).casefold()
        return normalize(deterministic) == normalize(llm)
    return deterministic == llm


def merge_extractions(
    deterministic: ExtractedInvoice, llm: ExtractedInvoice
) -> ExtractedInvoice:
    merged = deterministic.model_copy(deep=True)
    merged.llm_used = True
    merged.method = f"{deterministic.method}+llm"
    warnings = list(merged.warnings)

    for name, deterministic_field in deterministic.field_map().items():
        llm_field: FieldValue = getattr(llm, name)
        if deterministic_field.value is None and llm_field.value is not None:
            setattr(merged, name, llm_field)
            warnings.append(f"LLM supplied {name.replace('_', ' ')} during optional extraction.")
        elif deterministic_field.value is not None and llm_field.value is not None:
            if not _same_value(deterministic_field.value, llm_field.value):
                warnings.append(
                    f"LLM value for {name.replace('_', ' ')} disagreed with deterministic extraction; the deterministic value was kept."
                )

    if not deterministic.line_items and llm.line_items:
        merged.line_items = [item.model_copy(deep=True) for item in llm.line_items]
        merged.line_items_source = llm.line_items_source or ExtractionSource.LLM
        merged.line_items_confidence = llm.line_items_confidence
        merged.line_items_raw = llm.line_items_raw
        warnings.append("LLM supplied line items during optional extraction.")
    elif deterministic.line_items and llm.line_items:
        det_signatures = [
            (
                item.description,
                item.quantity,
                item.unit_price,
                item.total,
            )
            for item in deterministic.line_items
        ]
        llm_signatures = [
            (
                item.description,
                item.quantity,
                item.unit_price,
                item.total,
            )
            for item in llm.line_items
        ]
        if len(det_signatures) != len(llm_signatures) or any(
            not _same_value(left[0], right[0])
            or not _same_value(left[1], right[1])
            or not _same_value(left[2], right[2])
            or not _same_value(left[3], right[3])
            for left, right in zip(det_signatures, llm_signatures)
        ):
            warnings.append(
                "LLM line items disagreed with deterministic extraction; the deterministic line items were kept."
            )

    merged.warnings = warnings
    return merged


def extract_invoice(
    content: bytes,
    settings: Settings | None = None,
    *,
    llm_extractor: GeminiExtractor | None = None,
) -> ExtractedInvoice:
    settings = settings or get_settings()
    pages, ocr_pages, page_warnings = extract_pages(content, settings)
    result = parse_invoice(pages)
    result.ocr_used = bool(ocr_pages)
    result.ocr_pages = ocr_pages
    result.warnings = [*page_warnings, *result.warnings]

    provider = (settings.extraction_llm_provider or "none").strip().lower()
    if provider != "gemini":
        return result

    api_key = settings.gemini_api_key or ""
    if llm_extractor is None and not api_key:
        result.warnings.append(
            "Gemini extraction was requested but GEMINI_API_KEY is not configured; deterministic extraction was used."
        )
        return result

    extractor = llm_extractor or GeminiExtractor(
        api_key=api_key,
        model=settings.gemini_model,
        timeout_seconds=settings.gemini_timeout_seconds,
        confidence=settings.llm_confidence,
    )

    llm_result: ExtractedInvoice | None = None
    last_error: str | None = None
    for attempt in range(2):
        try:
            llm_result = extractor.extract(result.raw_text)
            break
        except LLMExtractionError as exc:
            last_error = str(exc)
            logger.warning("Optional Gemini extraction attempt %s failed: %s", attempt + 1, exc)
        except Exception:
            last_error = "Unexpected LLM extraction failure."
            logger.exception("Optional Gemini extraction failed unexpectedly")
            break

    if llm_result is None:
        result.warnings.append(
            f"Optional LLM extraction failed; deterministic extraction was used. {last_error or ''}".strip()
        )
        return result

    return merge_extractions(result, llm_result)
