from __future__ import annotations

import io
from dataclasses import dataclass, field

import fitz  # PyMuPDF
import pytesseract
from PIL import Image

from app.core.config import Settings, get_settings
from app.core.exceptions import ExtractionError
from app.models.enums import ExtractionSource


@dataclass
class TextWord:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def center_x(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def center_y(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass
class TextLine:
    text: str
    words: list[TextWord]
    y0: float
    x0: float
    source: ExtractionSource

    @property
    def yn(self) -> float:
        return self.y0


@dataclass
class PageContent:
    page_number: int
    width: float
    height: float
    source: ExtractionSource
    text: str
    lines: list[TextLine] = field(default_factory=list)
    rows: list[TextLine] = field(default_factory=list)


def _alnum_count(text: str) -> int:
    return sum(1 for ch in text if ch.isalnum())


def _visual_rows_from_lines(lines: list[TextLine], source: ExtractionSource) -> list[TextLine]:
    words = [word for line in lines for word in line.words if word.text and word.text.strip()]
    if not words or not any(word.x1 > word.x0 or word.y1 > word.y0 for word in words):
        return []

    heights = sorted(max(word.y1 - word.y0, 1.0) for word in words)
    tolerance = max(2.0, heights[len(heights) // 2] * 0.45)
    ordered = sorted(words, key=lambda word: (word.center_y, word.x0))

    grouped: list[list[TextWord]] = []
    row_centers: list[float] = []
    for word in ordered:
        center_y = word.center_y
        best_index: int | None = None
        best_delta = tolerance
        for index in range(len(grouped) - 1, -1, -1):
            delta = abs(center_y - row_centers[index])
            if delta <= best_delta:
                best_index = index
                best_delta = delta
        if best_index is None:
            grouped.append([word])
            row_centers.append(center_y)
        else:
            grouped[best_index].append(word)
            centers = [(item.y0 + item.y1) / 2 for item in grouped[best_index]]
            row_centers[best_index] = sum(centers) / len(centers)

    rows: list[TextLine] = []
    for group in grouped:
        group.sort(key=lambda word: (word.x0, word.center_y))
        text = " ".join(word.text.strip() for word in group)
        if not text.strip():
            continue
        rows.append(
            TextLine(
                text=text,
                words=group,
                y0=min(word.y0 for word in group),
                x0=min(word.x0 for word in group),
                source=source,
            )
        )
    rows.sort(key=lambda line: (line.y0, line.x0))
    return rows


def _lines_from_pdf_words(words: list[tuple], source: ExtractionSource) -> list[TextLine]:
    grouped: dict[tuple[int, int], list[TextWord]] = {}
    for word in words:
        if len(word) < 8:
            continue
        x0, y0, x1, y1, text, block_no, line_no, _word_no = word[:8]
        cleaned = str(text).strip()
        if not cleaned:
            continue
        grouped.setdefault((int(block_no), int(line_no)), []).append(
            TextWord(str(text), float(x0), float(y0), float(x1), float(y1))
        )

    lines: list[TextLine] = []
    for _key, line_words in grouped.items():
        line_words.sort(key=lambda w: w.x0)
        text = " ".join(w.text for w in line_words)
        if not text.strip():
            continue
        lines.append(
            TextLine(
                text=text,
                words=line_words,
                y0=min(w.y0 for w in line_words),
                x0=min(w.x0 for w in line_words),
                source=source,
            )
        )
    lines.sort(key=lambda line: (round(line.y0, 1), line.x0))
    return lines


def _ocr_page(page: fitz.Page, settings: Settings, page_number: int) -> PageContent:
    try:
        pixmap = page.get_pixmap(dpi=settings.ocr_dpi, colorspace=fitz.csGRAY, alpha=False)
        image = Image.open(io.BytesIO(pixmap.tobytes("png")))
        data = pytesseract.image_to_data(
            image,
            lang="eng",
            config="--psm 6",
            output_type=pytesseract.Output.DICT,
            timeout=120,
        )
    except pytesseract.TesseractNotFoundError as exc:
        raise ExtractionError(
            "OCR_UNAVAILABLE",
            "This PDF is scanned and requires OCR, but Tesseract is not available.",
        ) from exc
    except RuntimeError as exc:
        if "tesseract" in str(exc).lower():
            raise ExtractionError(
                "OCR_UNAVAILABLE",
                "This PDF is scanned and requires OCR, but Tesseract could not run.",
            ) from exc
        raise ExtractionError("OCR_FAILED", f"OCR failed on page {page_number}.") from exc
    except Exception as exc:
        raise ExtractionError("OCR_FAILED", f"OCR failed on page {page_number}.") from exc

    words_by_line: dict[tuple[int, int, int], list[tuple[int, TextWord]]] = {}
    count = len(data.get("text", []))
    for index in range(count):
        text = str(data["text"][index]).strip()
        if not text:
            continue
        try:
            conf = float(data["conf"][index])
        except (TypeError, ValueError):
            conf = -1.0
        if conf == -1.0 and not text:
            continue
        left = float(data["left"][index])
        top = float(data["top"][index])
        width = float(data["width"][index])
        height = float(data["height"][index])
        key = (
            int(data["block_num"][index]),
            int(data["par_num"][index]),
            int(data["line_num"][index]),
        )
        words_by_line.setdefault(key, []).append(
            (int(data["word_num"][index]), TextWord(text, left, top, left + width, top + height))
        )

    lines: list[TextLine] = []
    for _key, numbered_words in words_by_line.items():
        numbered_words.sort(key=lambda pair: (pair[0], pair[1].x0))
        line_words = [word for _, word in numbered_words]
        text = " ".join(word.text for word in line_words)
        if not text.strip():
            continue
        lines.append(
            TextLine(
                text=text,
                words=line_words,
                y0=min(word.y0 for word in line_words),
                x0=min(word.x0 for word in line_words),
                source=ExtractionSource.OCR,
            )
        )
    lines.sort(key=lambda line: (round(line.y0, 1), line.x0, key))
    rows = _visual_rows_from_lines(lines, ExtractionSource.OCR)
    return PageContent(
        page_number=page_number,
        width=float(image.width),
        height=float(image.height),
        source=ExtractionSource.OCR,
        text="\n".join(line.text for line in lines),
        lines=lines,
        rows=rows,
    )


def extract_pages(content: bytes, settings: Settings | None = None) -> tuple[list[PageContent], list[int], list[str]]:
    settings = settings or get_settings()

    if not content or not content.lstrip().startswith(b"%PDF-"):
        raise ExtractionError("PDF_UNREADABLE", "The uploaded file is not a valid PDF document.")

    try:
        document = fitz.open(stream=content, filetype="pdf")
    except Exception as exc:
        raise ExtractionError("PDF_UNREADABLE", "The PDF could not be opened or is corrupted.") from exc

    try:
        if document.is_encrypted or document.needs_pass:
            raise ExtractionError("PDF_ENCRYPTED", "Encrypted or password-protected PDFs cannot be processed.")
        if document.page_count == 0:
            raise ExtractionError("PDF_EMPTY", "The PDF contains no pages.")
        if document.page_count > settings.max_pdf_pages:
            raise ExtractionError(
                "PDF_TOO_MANY_PAGES",
                f"The PDF has {document.page_count} pages; the limit is {settings.max_pdf_pages}.",
            )

        if settings.tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

        pages: list[PageContent] = []
        ocr_pages: list[int] = []
        warnings: list[str] = []

        for index in range(document.page_count):
            page = document.load_page(index)
            page_number = index + 1
            raw_text = page.get_text("text") or ""
            chars = _alnum_count(raw_text)

            if chars >= settings.ocr_min_chars:
                words = page.get_text("words") or []
                lines = _lines_from_pdf_words(words, ExtractionSource.TEXT)
                if not lines:
                    lines = [
                        TextLine(
                            text=line.strip(),
                            words=[TextWord(line.strip(), 0, 0, 0, 0)] if line.strip() else [],
                            y0=float(i),
                            x0=0,
                            source=ExtractionSource.TEXT,
                        )
                        for i, line in enumerate(raw_text.splitlines())
                        if line.strip()
                    ]
                rows = _visual_rows_from_lines(lines, ExtractionSource.TEXT)
                pages.append(
                    PageContent(
                        page_number=page_number,
                        width=float(page.rect.width),
                        height=float(page.rect.height),
                        source=ExtractionSource.TEXT,
                        text=raw_text.strip(),
                        lines=lines,
                        rows=rows,
                    )
                )
                continue

            if not settings.ocr_enabled:
                raise ExtractionError(
                    "OCR_REQUIRED",
                    "The PDF appears to be scanned and needs OCR, but OCR is disabled.",
                )

            ocr_page = _ocr_page(page, settings, page_number)
            if _alnum_count(ocr_page.text) == 0:
                warnings.append(f"OCR produced no readable text on page {page_number}.")
            pages.append(ocr_page)
            ocr_pages.append(page_number)

        total_chars = sum(_alnum_count(page.text) for page in pages)
        if total_chars < 10:
            raise ExtractionError(
                "NO_EXTRACTABLE_TEXT",
                "No readable text could be extracted from the PDF.",
            )

        return pages, ocr_pages, warnings
    finally:
        document.close()
