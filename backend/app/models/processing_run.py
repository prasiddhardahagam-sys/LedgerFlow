from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.enums import (
    Decision,
    FindingPolicy,
    FindingSeverity,
    ProcessingStage,
    RunStatus,
    RunTrigger,
    str_enum,
)

JSONType = JSON().with_variant(JSONB(), "postgresql")


class ProcessingRun(Base):
    __tablename__ = "processing_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    trigger: Mapped[RunTrigger] = mapped_column(
        str_enum(RunTrigger, "run_trigger"),
        nullable=False,
        default=RunTrigger.AUTO,
        server_default=RunTrigger.AUTO.value,
    )
    status: Mapped[RunStatus] = mapped_column(
        str_enum(RunStatus, "run_status"),
        nullable=False,
        default=RunStatus.QUEUED,
        server_default=RunStatus.QUEUED.value,
        index=True,
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision: Mapped[Decision | None] = mapped_column(str_enum(Decision, "run_decision"), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    explanation: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    extraction_data: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    reconciliation_data: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    duplicate_data: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    invoice: Mapped["Invoice"] = relationship(back_populates="runs")
    findings: Mapped[list["Finding"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="Finding.id"
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="AuditLog.id"
    )


class Finding(Base):
    __tablename__ = "findings"

    id: Mapped[int] = mapped_column(primary_key=True)
    processing_run_id: Mapped[int] = mapped_column(
        ForeignKey("processing_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stage: Mapped[ProcessingStage] = mapped_column(str_enum(ProcessingStage, "finding_stage"), nullable=False)
    code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    severity: Mapped[FindingSeverity] = mapped_column(
        str_enum(FindingSeverity, "finding_severity"), nullable=False
    )
    policy: Mapped[FindingPolicy] = mapped_column(
        str_enum(FindingPolicy, "finding_policy"), nullable=False
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
    field: Mapped[str | None] = mapped_column(String(100), nullable=True)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    run: Mapped["ProcessingRun"] = relationship(back_populates="findings")
