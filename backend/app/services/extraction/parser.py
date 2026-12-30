from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from app.models.enums import ExtractionSource

from .pdf import PageContent, TextLine, TextWord
from .types import ExtractedInvoice, ExtractedLineItem, FieldValue

LABELED_TEXT_CONFIDENCE = 0.95
LABELED_OCR_CONFIDENCE = 0.82
HEURISTIC_TEXT_CONFIDENCE = 0.65
HEURISTIC_OCR_CONFIDENCE = 0.60
TABLE_TEXT_CONFIDENCE = 0.92
TABLE_OCR_CONFIDENCE = 0.80
FALLBACK_TEXT_CONFIDENCE = 0.88
FALLBACK_OCR_CONFIDENCE = 0.78
CURRENCY_TEXT_CONFIDENCE = 0.92
CURRENCY_OCR_CONFIDENCE = 0.80

SPACE_RE = re.compile(r"[ \t\u00a0]+")
CURRENCY_CODE_RE = re.compile(r"\b(INR|USD|EUR|GBP)\b", re.IGNORECASE)
CURRENCY_SYMBOL_RE = re.compile(r"US\$|\$|₹|€|£|(?<![A-Za-z])Rs\.?(?![A-Za-z])", re.IGNORECASE)
CURRENCY_PREFIX = r"(?:US\$|INR|USD|EUR|GBP|Rs\.?|₹|\$|€|£)"
AMOUNT_TOKEN_RE = re.compile(
    CURRENCY_PREFIX + r"?\s*-?\(?\d[\d,]*(?:\.\d{1,4})?\)?",
    re.IGNORECASE,
)
SIMPLE_NUMBER_RE = re.compile(r"-?\d[\d,]*(?:\.\d{1,4})?")
STRIP_CURRENCY_RE = re.compile(
    r"US\$|\b(?:INR|USD|EUR|GBP)\b|Rs\.?|₹|\$|€|£",
    re.IGNORECASE,
)

INVOICE_NUMBER_PATTERNS = [
    re.compile(
        r"\b(?:tax\s+)?invoice\s*(?:number|no\.?|num\b|#)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/_.]*)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:bill|inv)\s*(?:number|no\.?|num\b|#)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/_.]*)",
        re.IGNORECASE,
    ),
]
HASH_INVOICE_NUMBER_RE = re.compile(r"^\s*#\s*([A-Z0-9][A-Z0-9\-/_.]*)\s*$", re.IGNORECASE)
INVOICE_HEADING_RE = re.compile(r"\b(?:tax\s+)?invoice\b", re.IGNORECASE)
HASH_INVOICE_HEADING_MAX_GAP = 80.0

PO_NUMBER_PATTERNS = [
    re.compile(
        r"\b(?:purchase\s+order|p\.?\s*o\.?)\s*(?:number|no\.?|num\b|ref(?:erence)?\b|#)\s*(?:[:#\-]\s*)?([A-Z0-9][A-Z0-9\-/_]*)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:purchase\s+order|p\.?\s*o\.?)\s*[:#]\s*([A-Z0-9][A-Z0-9\-/_]*)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(P\.?O\.?[-/_][A-Z0-9][A-Z0-9\-/_]*)",
        re.IGNORECASE,
    ),
]

VENDOR_LABEL_RE = re.compile(
    r"^\s*(?:(?:vendor|supplier|seller)\s*(?:name)?|bill(?:ed)?\s*(?:from|by)|issued\s+by|from)\s*[:\-]\s*(.+?)\s*$",
    re.IGNORECASE,
)
FIELD_LABEL_BOUNDARY_RE = re.compile(
    r"\s+(?=(?:(?:tax\s+)?invoice(?:\s*(?:number|no\.?|num|date))?\s*[:#\-]"
    r"|bill(?:\s*(?:number|no\.?|num|date))?\s*[:#\-]"
    r"|due\s+date\s*[:#\-]|purchase\s+order\s*[:#\-]|p\.?\s*o\.?\s*(?:number|no\.?|num|ref)?\s*[:#\-]"
    r"|currency\s*[:#\-]|sub\s*-?\s*total\s*[:#\-]|grand\s+total\s*[:#\-]"
    r"|amount\s+due\s*[:#\-]|balance\s+due\s*[:#\-]|order\s+id\s*[:#\-]"
    r"|ship\s+mode\s*[:#\-]|vendor(?:\s+name)?\s*[:#\-]|supplier\s*[:#\-]|seller\s*[:#\-]"
    r"|bill\s+to\s*[:#\-]|bill\s+from\s*[:#\-]|ship\s+to\s*[:#\-]|date\s*[:#\-]"
    r"|tax(?:\s+amount)?\s*[:#\-]|gst\w*\s*[:#\-]|vat\s*[:#\-]|shipping\s*[:#\-]"
    r"|total(?:\s+amount)?\s*[:#\-]|notes?\s*[:#\-]|terms?\s*[:#\-]))",
    re.IGNORECASE,
)

TAX_ID_PATTERNS = [
    re.compile(
        r"\b(?:gstin|gst\s*(?:in|no\.?|number|id)\b|tax\s*id|tin\b|abn\b|vat\s*(?:no\.?|number|id|reg(?:istration)?\s*no\.?)?)\s*[:\-]\s*([A-Z0-9][A-Z0-9\-/ ]{4,24})",
        re.IGNORECASE,
    ),
]

INVOICE_DATE_LABEL_RE = re.compile(
    r"\b(?:invoice\s+date|bill\s+date|date\s+of\s+invoice|inv\s+date|issue\s+date)\b",
    re.IGNORECASE,
)
DUE_DATE_LABEL_RE = re.compile(
    r"\b(?:due\s+date|payment\s+due(?:\s+date)?|due\s+on)\b",
    re.IGNORECASE,
)
STANDALONE_DATE_RE = re.compile(r"^\s*date\s*[:\-]", re.IGNORECASE)

SUBTOTAL_RE = re.compile(
    r"^(?:sub\s*-?\s*total|taxable\s+(?:value|amount)|net\s+(?:amount|total)|amount\s+before\s+tax)\b",
    re.IGNORECASE,
)
TAX_LINE_RE = re.compile(
    r"^(?:tax|gst|vat|cgst|sgst|igst|sales\s+tax|service\s+tax)\b",
    re.IGNORECASE,
)
TOTAL_RE = re.compile(
    r"^(?:grand\s+total|invoice\s+total|total\s+amount|total\s+payable|total\s+due|amount\s+due|balance\s+due|net\s+payable|total\b)",
    re.IGNORECASE,
)
TOTAL_NON_AMOUNT_RE = re.compile(
    r"^total\s+(?:tax|gst|vat|cgst|sgst|igst|qty|quantity|items?|units?|discount|weight|number)\b",
    re.IGNORECASE,
)
TAX_SKIP_RE = re.compile(
    r"\b(?:invoice|gstin|pan|registration|tax\s*id|tax\s*no|gst\s*no|gst\s*id)\b",
    re.IGNORECASE,
)
SUMMARY_BREAK_RE = re.compile(
    r"^(?:sub\s*-?\s*total|tax\b|gst\b|vat\b|cgst\b|sgst\b|igst\b|total\b|grand\s+total|amount\s+due|balance\s+due|thank\s+you|terms?\b|notes?\b|bank\s+details|payment\s+details|authorized\s+signatory)",
    re.IGNORECASE,
)

HEADER_DESC_TOKENS = {
    "description",
    "descriptions",
    "item",
    "items",
    "particulars",
    "particular",
    "service",
    "services",
    "product",
    "products",
}
HEADER_QTY_TOKENS = {"qty", "quantity", "qnty", "units", "unit"}
HEADER_PRICE_TOKENS = {"rate", "price", "cost"}
HEADER_AMOUNT_TOKENS = {"amount", "total"}

ROW_FALLBACK_RE = re.compile(
    r"^(?P<desc>.+?)\s+(?P<qty>\d[\d,]*(?:\.\d+)?)\s+"
    r"(?P<price>" + CURRENCY_PREFIX + r"?\s*-?\(?\d[\d,]*(?:\.\d+)?\)?)\s+"
    r"(?P<total>" + CURRENCY_PREFIX + r"?\s*-?\(?\d[\d,]*(?:\.\d+)?\)?)\s*$",
    re.IGNORECASE,
)

MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

YMD_RE = re.compile(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b")
DMY_RE = re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})\b")
D_MONTH_Y_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?[\s\-/]+([A-Za-z]{3,9})\.?,?[\s\-/]+(\d{2,4})\b",
    re.IGNORECASE,
)
MONTH_D_Y_RE = re.compile(
    r"\b([A-Za-z]{3,9})\.?[\s\-/]+(\d{1,2})(?:st|nd|rd|th)?,?[\s\-/]+(\d{2,4})\b",
    re.IGNORECASE,
)


def clean_spaces(text: str) -> str:
    return SPACE_RE.sub(" ", text.replace("\n", " ")).strip()


def _clean_text_value(text: str) -> str:
    return clean_spaces(text).strip(" :;,-_")


def _normalize_year(year: int) -> int | None:
    if year < 100:
        year = 2000 + year if year <= 69 else 1900 + year
    if 1900 <= year <= 2100:
        return year
    return None


def _make_date(year: int, month: int, day: int) -> date | None:
    normalized_year = _normalize_year(year)
    if normalized_year is None:
        return None
    try:
        return date(normalized_year, month, day)
    except ValueError:
        return None


def _month_number(text: str) -> int | None:
    return MONTHS.get(text.strip().lower().strip("."))


def parse_date_text(text: str) -> date | None:
    if not text:
        return None

    for match in YMD_RE.finditer(text):
        parsed = _make_date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        if parsed:
            return parsed

    for match in DMY_RE.finditer(text):
        first, second, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
        parsed = _make_date(year, second, first)
        if parsed:
            return parsed
        parsed = _make_date(year, first, second)
        if parsed:
            return parsed

    for match in D_MONTH_Y_RE.finditer(text):
        month = _month_number(match.group(2))
        if month:
            parsed = _make_date(int(match.group(3)), month, int(match.group(1)))
            if parsed:
                return parsed

    for match in MONTH_D_Y_RE.finditer(text):
        month = _month_number(match.group(1))
        if month:
            parsed = _make_date(int(match.group(3)), month, int(match.group(2)))
            if parsed:
                return parsed

    return None


def parse_amount(text: str) -> Decimal | None:
    if not text:
        return None
    value = text.strip()
    negative = False
    if value.startswith("(") and value.endswith(")"):
        negative = True
        value = value[1:-1]
    value = STRIP_CURRENCY_RE.sub("", value)
    value = value.replace(",", "").replace(" ", "").strip()
    if value.startswith("(") and value.endswith(")"):
        negative = True
        value = value[1:-1]
    value = value.strip("-")
    if not value:
        return None
    try:
        parsed = Decimal(value)
    except InvalidOperation:
        return None
    if not parsed.is_finite():
        return None
    if negative:
        parsed = -parsed
    return parsed


def _first_number(text: str, *, prefer_last_amount: bool = False) -> tuple[Decimal | None, str | None]:
    token = None
    if prefer_last_amount:
        for match in AMOUNT_TOKEN_RE.finditer(text):
            token = match
        if token is None:
            return None, None
        return parse_amount(token.group(0)), token.group(0)

    for token in AMOUNT_TOKEN_RE.finditer(text):
        parsed = parse_amount(token.group(0))
        if parsed is not None:
            return parsed, token.group(0)
    return None, None


def _line_confidence(source: ExtractionSource, *, labeled: bool = True) -> float:
    if source == ExtractionSource.OCR:
        return LABELED_OCR_CONFIDENCE if labeled else HEURISTIC_OCR_CONFIDENCE
    return LABELED_TEXT_CONFIDENCE if labeled else HEURISTIC_TEXT_CONFIDENCE


@dataclass
class Candidate:
    value: object
    line: TextLine
    raw: str
    key: str | None = None


def _page_rows(page: PageContent) -> list[TextLine]:
    return page.rows or page.lines


def _page_reading_text(page: PageContent) -> str:
    if page.rows:
        return "\n".join(row.text for row in page.rows)
    return page.text


def _all_rows(pages: list[PageContent]) -> Iterable[tuple[PageContent, TextLine]]:
    for page in pages:
        for line in _page_rows(page):
            if line.text and line.text.strip():
                yield page, line


def _trim_at_field_label(text: str) -> str:
    match = FIELD_LABEL_BOUNDARY_RE.search(text)
    if match:
        return text[: match.start()].strip()
    return text.strip()


def _resolve_candidates(
    candidates: list[Candidate],
    label: str,
    warnings: list[str],
    *,
    key_fn: Callable[[object], str] | None = None,
) -> FieldValue:
    if not candidates:
        return FieldValue.missing()

    key_fn = key_fn or (lambda value: str(value))
    unique: dict[str, Candidate] = {}
    for candidate in candidates:
        unique.setdefault(key_fn(candidate.value), candidate)

    if len(unique) > 1:
        warnings.append(f"Multiple conflicting values were found for {label}.")
        return FieldValue.missing()

    chosen = next(iter(unique.values()))
    return FieldValue.present(
        chosen.value,
        source=chosen.line.source,
        confidence=_line_confidence(chosen.line.source),
        raw=chosen.raw,
    )


def _find_invoice_number(
    pages: list[PageContent], warnings: list[str]
) -> FieldValue:
    candidates: list[Candidate] = []
    invalid = {"NO", "NUMBER", "NUM", "INVOICE", "DATE", "TAX", "TOTAL", "BILL"}

    def add_candidate(value: str, line: TextLine, raw: str) -> None:
        value = _clean_text_value(value).rstrip(".")
        if (
            2 <= len(value) <= 40
            and any(ch.isalnum() for ch in value)
            and value.upper() not in invalid
        ):
            candidates.append(
                Candidate(
                    value=value,
                    line=line,
                    raw=raw,
                    key=re.sub(r"\s+", "", value).upper(),
                )
            )

    for page in pages:
        heading_y: float | None = None
        for line in _page_rows(page):
            text = clean_spaces(line.text)
            if not text:
                continue

            matched_labeled = False
            for pattern in INVOICE_NUMBER_PATTERNS:
                match = pattern.search(text)
                if not match:
                    continue
                add_candidate(match.group(1), line, match.group(0))
                matched_labeled = True
                break
            if matched_labeled:
                continue

            if INVOICE_HEADING_RE.search(text) and not HASH_INVOICE_NUMBER_RE.match(text):
                heading_y = line.y0
                continue

            if heading_y is not None and line.y0 - heading_y <= HASH_INVOICE_HEADING_MAX_GAP:
                match = HASH_INVOICE_NUMBER_RE.match(text)
                if match:
                    add_candidate(match.group(1), line, match.group(0).strip())

    return _resolve_candidates(
        candidates,
        "the invoice number",
        warnings,
        key_fn=lambda value: re.sub(r"\s+", "", str(value)).upper(),
    )


def _find_po_number(pages: list[PageContent], warnings: list[str]) -> FieldValue:
    candidates: list[Candidate] = []
    for _page, line in _all_rows(pages):
        matched_this_line = False
        for pattern in PO_NUMBER_PATTERNS:
            for match in pattern.finditer(line.text):
                value = _clean_text_value(match.group(1)).rstrip(".")
                if (
                    3 <= len(value) <= 40
                    and any(ch.isdigit() for ch in value)
                    and value.upper() not in {"PURCHASE", "ORDER", "NUMBER", "REF"}
                ):
                    candidates.append(
                        Candidate(
                            value=value,
                            line=line,
                            raw=match.group(0),
                            key=re.sub(r"\s+", "", value).upper(),
                        )
                    )
                    matched_this_line = True
            if matched_this_line:
                break
    return _resolve_candidates(
        candidates,
        "the purchase order number",
        warnings,
        key_fn=lambda value: re.sub(r"\s+", "", str(value)).upper(),
    )


def _find_vendor_name(pages: list[PageContent], warnings: list[str]) -> FieldValue:
    candidates: list[Candidate] = []
    for _page, line in _all_rows(pages):
        match = VENDOR_LABEL_RE.match(line.text)
        if not match:
            continue
        value = _trim_at_field_label(_clean_text_value(match.group(1)))
        value = re.sub(r"[,;]+$", "", value).strip()
        if (
            2 <= len(value) <= 120
            and sum(ch.isalpha() for ch in value) >= 2
            and value.upper() not in {"VENDOR", "SUPPLIER", "SELLER", "NONE"}
        ):
            candidates.append(
                Candidate(
                    value=value,
                    line=line,
                    raw=line.text.strip(),
                    key=re.sub(r"[^a-z0-9]+", "", value.lower()),
                )
            )

    if candidates:
        return _resolve_candidates(
            candidates,
            "the vendor name",
            warnings,
            key_fn=lambda value: re.sub(r"[^a-z0-9]+", "", str(value).lower()),
        )

    if not pages:
        return FieldValue.missing()

    skip_contains = re.compile(
        r"\b(?:invoice|tax\s+invoice|bill|receipt|original|duplicate|cash\s+memo|e-invoice|irn|ack\s+no)\b",
        re.IGNORECASE,
    )
    for page in pages[:1]:
        for line in page.lines[:10]:
            text = clean_spaces(line.text)
            lower = text.lower()
            if not text or len(text) > 100:
                continue
            if skip_contains.search(lower):
                continue
            if re.search(r"[:@]|www\.|\.com\b|https?://", lower):
                continue
            if re.search(r"\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{4}[-/.]\d{1,2}[-/.]\d{1,2}", lower):
                continue
            if sum(ch.isalpha() for ch in text) < 3:
                continue
            if re.match(
                r"^(?:date|invoice|bill|gst|tax|po|purchase|due|page|phone|email|address|to|ship|billing)\b",
                lower,
            ):
                continue
            value = text.strip(" :;,-_")
            if len(value) >= 2:
                return FieldValue.present(
                    value,
                    source=line.source,
                    confidence=_line_confidence(line.source, labeled=False),
                    raw=line.text.strip(),
                )
    return FieldValue.missing()


def _find_tax_id(pages: list[PageContent], warnings: list[str]) -> FieldValue:
    candidates: list[Candidate] = []
    for _page, line in _all_rows(pages):
        for pattern in TAX_ID_PATTERNS:
            match = pattern.search(line.text)
            if not match:
                continue
            raw_value = _trim_at_field_label(
                clean_spaces(match.group(1)).strip(" -/:;,.")
            )
            if 5 <= len(raw_value) <= 30 and any(ch.isalnum() for ch in raw_value):
                candidates.append(
                    Candidate(
                        value=raw_value,
                        line=line,
                        raw=match.group(0).strip(),
                        key=re.sub(r"[^A-Z0-9]+", "", raw_value.upper()),
                    )
                )
            break
    return _resolve_candidates(
        candidates,
        "the vendor tax ID",
        warnings,
        key_fn=lambda value: re.sub(r"[^A-Z0-9]+", "", str(value).upper()),
    )


def _find_date_field(
    pages: list[PageContent],
    label_re: re.Pattern[str],
    label: str,
    warnings: list[str],
    *,
    standalone: bool = False,
) -> FieldValue:
    candidates: list[Candidate] = []
    for _page, line in _all_rows(pages):
        if not label_re.search(line.text):
            continue
        parsed = parse_date_text(line.text)
        if parsed:
            candidates.append(
                Candidate(value=parsed, line=line, raw=line.text.strip(), key=parsed.isoformat())
            )

    if not candidates and standalone:
        for _page, line in _all_rows(pages):
            if not STANDALONE_DATE_RE.match(line.text):
                continue
            parsed = parse_date_text(line.text)
            if parsed:
                candidates.append(
                    Candidate(value=parsed, line=line, raw=line.text.strip(), key=parsed.isoformat())
                )

    return _resolve_candidates(
        candidates,
        label,
        warnings,
        key_fn=lambda value: value.isoformat() if isinstance(value, date) else str(value),
    )


@dataclass
class AmountCandidate:
    value: Decimal
    priority: int
    line: TextLine
    raw: str


def _amount_category(line_text: str) -> tuple[str, int] | None:
    lower = clean_spaces(line_text).lower()
    if SUBTOTAL_RE.match(lower):
        priority = 2 if lower.startswith("sub") else 1
        return "subtotal", priority
    if TAX_LINE_RE.match(lower):
        if TAX_SKIP_RE.search(lower):
            return None
        return "tax", 1
    if TOTAL_RE.match(lower):
        if TOTAL_NON_AMOUNT_RE.match(lower):
            return None
        if re.match(r"^grand\s+total", lower):
            priority = 3
        elif re.match(
            r"^(?:invoice\s+total|total\s+amount|total\s+payable|total\s+due|amount\s+due|balance\s+due|net\s+payable)",
            lower,
        ):
            priority = 2
        else:
            priority = 1
        return "total", priority
    return None


def _find_amount_fields(
    pages: list[PageContent], warnings: list[str]
) -> tuple[FieldValue, FieldValue, FieldValue]:
    buckets: dict[str, list[AmountCandidate]] = {"subtotal": [], "tax": [], "total": []}
    for _page, line in _all_rows(pages):
        category = _amount_category(line.text)
        if category is None:
            continue
        name, priority = category
        value, raw = _first_number(line.text, prefer_last_amount=True)
        if value is None or raw is None:
            continue
        buckets[name].append(AmountCandidate(value=value, priority=priority, line=line, raw=raw))

    def pick(name: str, label: str) -> FieldValue:
        candidates = buckets[name]
        if not candidates:
            return FieldValue.missing()
        max_priority = max(c.priority for c in candidates)
        top = [c for c in candidates if c.priority == max_priority]
        unique: dict[Decimal, AmountCandidate] = {}
        for candidate in top:
            unique.setdefault(candidate.value, candidate)
        if len(unique) > 1:
            warnings.append(f"Multiple conflicting values were found for the {label} amount.")
            return FieldValue.missing()
        chosen = next(iter(unique.values()))
        return FieldValue.present(
            chosen.value,
            source=chosen.line.source,
            confidence=_line_confidence(chosen.line.source),
            raw=chosen.raw,
        )

    return pick("subtotal", "subtotal"), pick("tax", "tax"), pick("total", "total")


@dataclass
class CurrencyOccurrence:
    currency: str
    weight: int
    source: ExtractionSource


def _detect_currency(pages: list[PageContent], warnings: list[str]) -> FieldValue:
    occurrences: list[CurrencyOccurrence] = []
    for page, line in _all_rows(pages):
        for match in CURRENCY_CODE_RE.finditer(line.text):
            occurrences.append(
                CurrencyOccurrence(match.group(1).upper(), 2, page.source)
            )
        for match in CURRENCY_SYMBOL_RE.finditer(line.text):
            token = match.group(0).lower()
            if token.startswith("rs"):
                currency = "INR"
            elif token == "us$" or token == "$":
                currency = "USD"
            elif token == "₹":
                currency = "INR"
            elif token == "€":
                currency = "EUR"
            elif token == "£":
                currency = "GBP"
            else:
                continue
            occurrences.append(CurrencyOccurrence(currency, 1, page.source))

    if not occurrences:
        return FieldValue.missing()

    scores: dict[str, int] = {}
    weighted_source: dict[str, int] = {}
    for occurrence in occurrences:
        scores[occurrence.currency] = scores.get(occurrence.currency, 0) + occurrence.weight
        if occurrence.source == ExtractionSource.OCR:
            weighted_source[occurrence.currency] = weighted_source.get(occurrence.currency, 0) + 1

    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        warnings.append("Multiple currencies were detected and the invoice currency is ambiguous.")
        return FieldValue.missing()
    currency, _ = ranked[0]
    source = ExtractionSource.OCR if weighted_source.get(currency, 0) > 0 else ExtractionSource.TEXT
    confidence = (
        CURRENCY_OCR_CONFIDENCE if source == ExtractionSource.OCR else CURRENCY_TEXT_CONFIDENCE
    )
    return FieldValue.present(currency, source=source, confidence=confidence, raw=currency)


@dataclass
class ParsedRow:
    description: str
    quantity: Decimal
    unit_price: Decimal
    total: Decimal | None
    source: ExtractionSource
    confidence: float
    raw: str


@dataclass
class HeaderAnchors:
    qty_x0: float
    qty_center: float
    price_center: float
    amount_center: float


def _token_norm(word: TextWord) -> str:
    return re.sub(r"[^a-z]", "", word.text.lower())


def _header_anchors(line: TextLine) -> HeaderAnchors | None:
    if len(line.words) < 3:
        return None

    columns: dict[str, list[TextWord]] = {
        "desc": [],
        "qty": [],
        "price": [],
        "amount": [],
    }
    tokens = [(word, _token_norm(word)) for word in line.words]

    index = 0
    while index < len(tokens):
        word, token = tokens[index]
        next_token = tokens[index + 1][1] if index + 1 < len(tokens) else ""
        if token in HEADER_DESC_TOKENS:
            columns["desc"].append(word)
        elif token == "unit" and next_token in {"price", "cost"}:
            columns["price"].extend([word, tokens[index + 1][0]])
            index += 2
            continue
        elif token in HEADER_QTY_TOKENS:
            columns["qty"].append(word)
        elif token in HEADER_PRICE_TOKENS:
            columns["price"].append(word)
        elif token == "line" and next_token in {"total", "amount"}:
            columns["amount"].extend([word, tokens[index + 1][0]])
            index += 2
            continue
        elif token in HEADER_AMOUNT_TOKENS:
            columns["amount"].append(word)
        index += 1

    if any(not words for words in columns.values()):
        return None

    def center(words: list[TextWord]) -> float:
        return sum(word.center_x for word in words) / len(words)

    desc_center = center(columns["desc"])
    qty_center = center(columns["qty"])
    price_center = center(columns["price"])
    amount_center = center(columns["amount"])
    if not (desc_center < qty_center < price_center < amount_center):
        return None
    return HeaderAnchors(
        qty_x0=min(word.x0 for word in columns["qty"]),
        qty_center=qty_center,
        price_center=price_center,
        amount_center=amount_center,
    )


def _assign_row_words(line: TextLine, anchors: HeaderAnchors) -> dict[str, list[TextWord]]:
    cells: dict[str, list[TextWord]] = {"desc": [], "qty": [], "price": [], "amount": []}
    numeric_columns = (
        ("qty", anchors.qty_center),
        ("price", anchors.price_center),
        ("amount", anchors.amount_center),
    )
    description_boundary = anchors.qty_x0 - 2.0
    for word in line.words:
        if word.center_x < description_boundary:
            cells["desc"].append(word)
            continue
        column, _ = min(
            numeric_columns,
            key=lambda item: abs(word.center_x - item[1]),
        )
        cells[column].append(word)
    return cells


def _parse_row_cells(cells: dict[str, list[TextWord]]) -> tuple[str, Decimal | None, Decimal | None, Decimal | None]:
    description = clean_spaces(" ".join(w.text for w in cells["desc"])).strip()
    qty_text = " ".join(w.text for w in cells["qty"])
    price_text = " ".join(w.text for w in cells["price"])
    total_text = " ".join(w.text for w in cells["amount"])

    qty: Decimal | None = None
    qty_match = SIMPLE_NUMBER_RE.search(qty_text)
    if qty_match:
        qty = parse_amount(qty_match.group(0))

    price, _ = _first_number(price_text) if price_text.strip() else (None, None)
    total, _ = _first_number(total_text) if total_text.strip() else (None, None)
    return description, qty, price, total


def _parse_line_items(pages: list[PageContent], warnings: list[str]) -> tuple[list[ExtractedLineItem], ExtractionSource, float | None, str | None]:
    rows: list[ParsedRow] = []
    seen_raw: set[str] = set()

    for page in pages:
        header: HeaderAnchors | None = None
        last_table_row: ParsedRow | None = None
        last_table_y: float | None = None

        for line in _page_rows(page):
            text = clean_spaces(line.text)
            if not text or text in seen_raw:
                continue

            maybe_header = _header_anchors(line)
            if maybe_header is not None:
                header = maybe_header
                last_table_row = None
                last_table_y = None
                continue

            if header is not None and SUMMARY_BREAK_RE.match(text):
                header = None
                last_table_row = None
                last_table_y = None
                continue

            if header is not None:
                cells = _assign_row_words(line, header)
                description, qty, price, total = _parse_row_cells(cells)
                raw = line.text.strip()
                has_numeric_cells = any(cells[name] for name in ("qty", "price", "amount"))
                line_height = max((word.y1 - word.y0 for word in line.words), default=0.0)
                is_continuation = (
                    bool(description)
                    and len(description) >= 2
                    and not has_numeric_cells
                    and last_table_row is not None
                    and last_table_y is not None
                    and line.y0 - last_table_y <= max(line_height, 8.0) * 2.5
                )
                if is_continuation:
                    last_table_row.description = clean_spaces(
                        f"{last_table_row.description} {description}"
                    ).strip(" :-")
                    last_table_row.raw = f"{last_table_row.raw} {raw}".strip()
                    last_table_y = line.y0
                    seen_raw.add(text)
                    continue
                if (
                    description
                    and len(description) >= 2
                    and qty is not None
                    and price is not None
                ):
                    confidence = (
                        TABLE_OCR_CONFIDENCE
                        if line.source == ExtractionSource.OCR
                        else TABLE_TEXT_CONFIDENCE
                    )
                    row = ParsedRow(
                        description=description.strip(" :-"),
                        quantity=qty,
                        unit_price=price,
                        total=total,
                        source=line.source,
                        confidence=confidence,
                        raw=raw,
                    )
                    rows.append(row)
                    seen_raw.add(text)
                    last_table_row = row
                    last_table_y = line.y0
                    continue

            if SUMMARY_BREAK_RE.match(text):
                continue

            match = ROW_FALLBACK_RE.match(text)
            if not match:
                continue
            description = match.group("desc").strip(" :-")
            quantity = parse_amount(match.group("qty"))
            unit_price = parse_amount(match.group("price"))
            total = parse_amount(match.group("total"))
            if not description or len(description) < 2:
                continue
            if quantity is None or unit_price is None or total is None:
                continue
            if sum(ch.isalpha() for ch in description) < 2:
                continue
            if re.match(
                r"^(?:sub\s*-?\s*total|tax\b|gst\b|vat\b|cgst\b|sgst\b|igst\b|total\b|grand\s+total|amount\s+due)",
                description.lower(),
            ):
                continue
            confidence = (
                FALLBACK_OCR_CONFIDENCE
                if line.source == ExtractionSource.OCR
                else FALLBACK_TEXT_CONFIDENCE
            )
            row = ParsedRow(
                description=description,
                quantity=quantity,
                unit_price=unit_price,
                total=total,
                source=line.source,
                confidence=confidence,
                raw=line.text.strip(),
            )
            rows.append(row)
            seen_raw.add(text)
            if header is not None:
                last_table_row = row
                last_table_y = line.y0

    if not rows:
        warnings.append("No line items could be extracted from the invoice table.")
        return [], ExtractionSource.NONE, None, None

    items = [
        ExtractedLineItem(
            description=row.description,
            quantity=row.quantity,
            unit_price=row.unit_price,
            total=row.total,
            source=row.source,
            confidence=row.confidence,
            raw=row.raw,
        )
        for row in rows
    ]
    source = (
        ExtractionSource.OCR
        if any(row.source == ExtractionSource.OCR for row in rows)
        else ExtractionSource.TEXT
    )
    confidence = min(row.confidence for row in rows)
    raw = "\n".join(row.raw for row in rows)
    return items, source, confidence, raw


def parse_invoice(pages: list[PageContent]) -> ExtractedInvoice:
    warnings: list[str] = []
    raw_text = "\n\n".join(
        f"--- Page {page.page_number} ---\n{_page_reading_text(page)}" for page in pages
    )
    ocr_pages = [
        page.page_number for page in pages if page.source == ExtractionSource.OCR
    ]
    if all(page.source == ExtractionSource.OCR for page in pages):
        method = "ocr"
    elif any(page.source == ExtractionSource.OCR for page in pages):
        method = "text+ocr"
    else:
        method = "text"

    vendor_name = _find_vendor_name(pages, warnings)
    vendor_tax_id = _find_tax_id(pages, warnings)
    invoice_number = _find_invoice_number(pages, warnings)
    invoice_date = _find_date_field(
        pages, INVOICE_DATE_LABEL_RE, "invoice date", warnings, standalone=True
    )
    due_date = _find_date_field(pages, DUE_DATE_LABEL_RE, "due date", warnings)
    po_number = _find_po_number(pages, warnings)
    currency = _detect_currency(pages, warnings)
    subtotal, tax_amount, total_amount = _find_amount_fields(pages, warnings)
    line_items, line_items_source, line_items_confidence, line_items_raw = _parse_line_items(
        pages, warnings
    )

    return ExtractedInvoice(
        vendor_name=vendor_name,
        vendor_tax_id=vendor_tax_id,
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        due_date=due_date,
        po_number=po_number,
        currency=currency,
        subtotal=subtotal,
        tax_amount=tax_amount,
        total_amount=total_amount,
        line_items=line_items,
        line_items_source=line_items_source,
        line_items_confidence=line_items_confidence,
        line_items_raw=line_items_raw,
        raw_text=raw_text,
        method=method,
        page_count=len(pages),
        ocr_used=bool(ocr_pages),
        ocr_pages=ocr_pages,
        warnings=warnings,
    )
