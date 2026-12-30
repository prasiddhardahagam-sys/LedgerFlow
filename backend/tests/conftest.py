from __future__ import annotations

import os
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.models import Base
from app.models.enums import ExtractionSource
from app.services.extraction.types import ExtractedInvoice, ExtractedLineItem, FieldValue


def _sample_dir() -> Path:
    candidates = []
    env_dir = os.environ.get("SAMPLE_DATA_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    candidates.append(Path(__file__).resolve().parents[2] / "sample_data" / "invoices")
    candidates.append(Path("/sample_data/invoices"))
    for candidate in candidates:
        if (candidate / "01_clean_invoice_sunrise.pdf").exists():
            return candidate
    raise RuntimeError("Sample invoice PDFs were not found. Run scripts/generate_sample_pdfs.py first.")


@pytest.fixture(scope="session")
def sample_dir() -> Path:
    return _sample_dir()


def _test_database_url() -> str:
    return os.environ.get(
        "TEST_DATABASE_URL",
        "postgresql+psycopg://ledgerflow:ledgerflow@localhost:5432/ledgerflow_test",
    )


@pytest.fixture(scope="session")
def db_engine():
    engine = create_engine(_test_database_url(), pool_pre_ping=True, future=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session_factory(db_engine):
    table_names = ", ".join(f'"{table.name}"' for table in reversed(Base.metadata.sorted_tables))
    with db_engine.begin() as connection:
        connection.execute(text(f"TRUNCATE TABLE {table_names} RESTART IDENTITY CASCADE"))
    factory = sessionmaker(
        bind=db_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    yield factory


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(
        _env_file=None,
        ocr_enabled=True,
        ocr_min_chars=60,
        max_pdf_pages=10,
        extraction_llm_provider="none",
        extraction_min_confidence=0.75,
        rounding_tolerance=Decimal("0.02"),
        default_po_tolerance_pct=Decimal("2.0"),
        material_variance_pct=Decimal("10.0"),
        tax_rate_tolerance_pct=Decimal("0.5"),
        worker_concurrency=1,
    )


def present(value: Any, *, source: ExtractionSource = ExtractionSource.TEXT, confidence: float = 0.95) -> FieldValue:
    return FieldValue.present(value, source=source, confidence=confidence)


@pytest.fixture
def invoice_factory():
    def _factory(**overrides: Any) -> ExtractedInvoice:
        base_values: dict[str, Any] = {
            "vendor_name": "Sunrise Office Supplies Pvt Ltd",
            "vendor_tax_id": "27AABCS1234F1Z5",
            "invoice_number": "INV-TEST-1001",
            "invoice_date": date(2026, 3, 15),
            "due_date": date(2026, 4, 14),
            "po_number": "PO-2026-001",
            "currency": "INR",
            "subtotal": Decimal("21000.00"),
            "tax_amount": Decimal("3780.00"),
            "total_amount": Decimal("24780.00"),
        }
        fields: dict[str, FieldValue] = {}
        for name, default in base_values.items():
            value = overrides.pop(name, default)
            if isinstance(value, FieldValue):
                fields[name] = value
            elif value is None:
                fields[name] = FieldValue.missing()
            else:
                fields[name] = present(value)

        line_items = overrides.pop(
            "line_items",
            [
                ExtractedLineItem(
                    description="A4 Copy Paper (80 GSM)",
                    quantity=Decimal("60"),
                    unit_price=Decimal("250"),
                    total=Decimal("15000"),
                    source=ExtractionSource.TEXT,
                    confidence=0.90,
                ),
                ExtractedLineItem(
                    description="Black Gel Pens (Pack of 10)",
                    quantity=Decimal("50"),
                    unit_price=Decimal("120"),
                    total=Decimal("6000"),
                    source=ExtractionSource.TEXT,
                    confidence=0.90,
                ),
            ],
        )
        if line_items is None:
            line_items = []

        extra: dict[str, Any] = {
            "line_items": line_items,
            "line_items_source": overrides.pop("line_items_source", ExtractionSource.TEXT),
            "line_items_confidence": overrides.pop("line_items_confidence", 0.90),
            "warnings": overrides.pop("warnings", []),
            "raw_text": overrides.pop("raw_text", ""),
            "method": overrides.pop("method", "text"),
            "page_count": overrides.pop("page_count", 1),
        }
        extra.update(overrides)
        return ExtractedInvoice(**fields, **extra)

    return _factory
