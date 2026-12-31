from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "LedgerFlow"
    environment: str = "development"
    api_prefix: str = "/api"

    database_url: str = "postgresql+psycopg://ledgerflow:ledgerflow@localhost:5432/ledgerflow"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    max_upload_mb: int = 10
    max_pdf_pages: int = 10
    ocr_enabled: bool = True
    ocr_min_chars: int = 60
    ocr_dpi: int = 250
    tesseract_cmd: str | None = None

    extraction_min_confidence: float = 0.75
    rounding_tolerance: Decimal = Decimal("0.02")
    default_po_tolerance_pct: Decimal = Decimal("2.0")
    material_variance_pct: Decimal = Decimal("10.0")
    tax_rate_tolerance_pct: Decimal = Decimal("0.5")
    supported_currencies: str = "INR,USD,EUR,GBP"

    extraction_llm_provider: Literal["none", "gemini"] = "none"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    gemini_timeout_seconds: float = 45.0
    llm_confidence: float = 0.8

    worker_concurrency: int = 1
    sync_processing: bool = False
    seed_on_startup: bool = True
    allow_demo_reset: bool = False
    demo_reset_token: str | None = None

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def supported_currency_set(self) -> set[str]:
        return {currency.strip().upper() for currency in self.supported_currencies.split(",") if currency.strip()}

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
