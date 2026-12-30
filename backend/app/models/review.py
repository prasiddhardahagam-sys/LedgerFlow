from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, JSON, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.enums import Decision, str_enum

JSONType = JSON().with_variant(JSONB(), "postgresql")


class ReviewDecision(Base):
    __tablename__ = "review_decisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    processing_run_id: Mapped[int] = mapped_column(
        ForeignKey("processing_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reviewer_name: Mapped[str] = mapped_column(String(150), nullable=False)
    decision: Mapped[Decision] = mapped_column(str_enum(Decision, "review_decision"), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    corrections: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    overridden_findings: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONType, nullable=True)
    evaluation: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    invoice: Mapped["Invoice"] = relationship(back_populates="review_decisions")
    run: Mapped["ProcessingRun"] = relationship()
