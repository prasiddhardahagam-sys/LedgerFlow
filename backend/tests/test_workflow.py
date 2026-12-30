from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.exceptions import ExtractionError
from app.database.seed import seed_database
from app.models import (
    STAGE_ORDER,
    AuditLog,
    ConsumptionSource,
    Decision,
    Finding,
    FindingPolicy,
    FindingSeverity,
    Invoice,
    InvoiceDocument,
    InvoiceStatus,
    POConsumption,
    ProcessingRun,
    ProcessingStage,
    PurchaseOrder,
    RunStatus,
    RunTrigger,
    Vendor,
)
from app.services.extraction.types import ExtractedInvoice, ExtractedLineItem, FieldValue
from app.services.normalization import normalize_reference
from app.services.workflow import ProcessingOutcome, process_run

SUNRISE_NAME = "Sunrise Office Supplies Pvt Ltd"
SUNRISE_TAX = "27AABCS1234F1Z5"


def field(value):
    if value is None:
        return FieldValue.missing()
    return FieldValue.present(value, source="text", confidence=0.95)


def make_line(description: str, quantity: str, unit_price: str, total: str) -> ExtractedLineItem:
    return ExtractedLineItem(
        description=description,
        quantity=Decimal(quantity),
        unit_price=Decimal(unit_price),
        total=Decimal(total),
        source="text",
        confidence=0.95,
    )


def make_extracted(
    *,
    invoice_number: str = "INV-TEST-1001",
    vendor_name: str = SUNRISE_NAME,
    vendor_tax_id: str = SUNRISE_TAX,
    invoice_date: date = date(2026, 3, 15),
    due_date: date = date(2026, 4, 14),
    po_number: str | None = "PO-2026-001",
    currency: str = "INR",
    subtotal: str = "21000.00",
    tax_amount: str = "3780.00",
    total_amount: str = "24780.00",
    line_items: list[ExtractedLineItem] | None = None,
) -> ExtractedInvoice:
    items = line_items or [
        make_line("A4 Copy Paper (80 GSM)", "60", "250", "15000"),
        make_line("Black Gel Pens (Pack of 10)", "50", "120", "6000"),
    ]
    return ExtractedInvoice(
        vendor_name=field(vendor_name),
        vendor_tax_id=field(vendor_tax_id),
        invoice_number=field(invoice_number),
        invoice_date=field(invoice_date),
        due_date=field(due_date),
        po_number=field(po_number),
        currency=field(currency),
        subtotal=field(Decimal(subtotal)),
        tax_amount=field(Decimal(tax_amount)),
        total_amount=field(Decimal(total_amount)),
        line_items=items,
        line_items_source="text",
        line_items_confidence=0.95,
        method="text",
        page_count=1,
    )


def maintenance_invoice(invoice_number: str, quantity: str, amount: str) -> ExtractedInvoice:
    total = Decimal(amount)
    return make_extracted(
        invoice_number=invoice_number,
        po_number="PO-2026-100",
        subtotal=str(total),
        tax_amount="0",
        total_amount=str(total),
        line_items=[
            make_line("Annual Maintenance Services", quantity, "1000", amount),
        ],
    )


def extraction_for(content: bytes, mapping: dict[bytes, ExtractedInvoice]) -> ExtractedInvoice:
    return mapping[content].model_copy(deep=True)


def queue_invoice(
    session_factory,
    content: bytes,
    *,
    filename: str = "invoice.pdf",
) -> tuple[int, int]:
    sha = hashlib.sha256(content).hexdigest()
    with session_factory() as session:
        invoice = Invoice(
            original_filename=filename,
            content_type="application/pdf",
            content_sha256=sha,
            file_size=len(content),
            status=InvoiceStatus.UPLOADED,
        )
        invoice.document = InvoiceDocument(
            filename=filename,
            content_type="application/pdf",
            size_bytes=len(content),
            sha256=sha,
            content=content,
        )
        session.add(invoice)
        session.flush()
        run = ProcessingRun(
            invoice_id=invoice.id,
            attempt=1,
            trigger=RunTrigger.AUTO,
            status=RunStatus.QUEUED,
        )
        session.add(run)
        session.commit()
        return invoice.id, run.id


def load_run(session, run_id: int) -> ProcessingRun:
    return session.scalar(
        select(ProcessingRun)
        .options(
            selectinload(ProcessingRun.findings),
            selectinload(ProcessingRun.audit_logs),
            selectinload(ProcessingRun.invoice).selectinload(Invoice.line_items),
            selectinload(ProcessingRun.invoice).selectinload(Invoice.document),
        )
        .where(ProcessingRun.id == run_id)
    )


@pytest.fixture
def seeded_factory(db_session_factory):
    with db_session_factory() as session:
        seed_database(session)
    return db_session_factory


def test_clean_invoice_is_processed_persisted_and_consumes_po(
    seeded_factory, sample_dir, settings
):
    content = (sample_dir / "01_clean_invoice_sunrise.pdf").read_bytes()
    invoice_id, run_id = queue_invoice(
        seeded_factory,
        content,
        filename="01_clean_invoice_sunrise.pdf",
    )

    outcome = process_run(run_id, session_factory=seeded_factory, settings=settings)

    assert outcome == ProcessingOutcome(
        run_id=run_id,
        invoice_id=invoice_id,
        status=RunStatus.COMPLETED,
        decision=Decision.APPROVED,
        reason=outcome.reason,
    )
    assert "All required validation, vendor, purchase-order, duplicate, and reconciliation checks passed." in outcome.reason

    with seeded_factory() as session:
        run = load_run(session, run_id)
        invoice = run.invoice
        vendor = session.scalar(select(Vendor).where(Vendor.tax_id == SUNRISE_TAX))
        po = session.scalar(
            select(PurchaseOrder)
            .options(selectinload(PurchaseOrder.items))
            .where(PurchaseOrder.po_number == "PO-2026-001")
        )

        assert run.status == RunStatus.COMPLETED
        assert run.started_at is not None
        assert run.completed_at is not None
        assert run.decision == Decision.APPROVED
        assert run.next_action == "Invoice is approved and eligible for payment scheduling."
        assert run.explanation["decision"] == "APPROVED"
        assert run.explanation["values"]["invoice"]["invoice_number"] == "INV-SUN-2026-1001"
        assert run.explanation["values"]["invoice"]["total_amount"] == "24780.00"
        assert run.explanation["values"]["purchase_order"]["po_number"] == "PO-2026-001"
        assert run.explanation["values"]["purchase_order"]["remaining_before"] == "36580.0000"
        assert run.extraction_data["vendor_name"]["value"] == SUNRISE_NAME
        assert run.extraction_data["invoice_number"]["value"] == "INV-SUN-2026-1001"
        assert run.duplicate_data["exact_duplicate"] is False
        assert run.duplicate_data["potential_duplicate"] is False
        assert run.reconciliation_data["status"] == "reconciled"
        assert run.reconciliation_data["balance"]["band"] == "ok"
        assert run.findings == []

        assert invoice.status == InvoiceStatus.APPROVED
        assert invoice.vendor_id == vendor.id
        assert invoice.purchase_order_id == po.id
        assert invoice.invoice_number == "INV-SUN-2026-1001"
        assert invoice.normalized_invoice_number == normalize_reference("INV-SUN-2026-1001")
        assert invoice.po_number_raw == "PO-2026-001"
        assert invoice.po_number_normalized == normalize_reference("PO-2026-001")
        assert invoice.invoice_date == date(2026, 3, 15)
        assert invoice.due_date == date(2026, 4, 14)
        assert invoice.currency == "INR"
        assert invoice.subtotal == Decimal("21000.0000")
        assert invoice.tax_amount == Decimal("3780.0000")
        assert invoice.total_amount == Decimal("24780.0000")
        assert invoice.decided_at is not None
        assert invoice.document.content == content
        assert invoice.document.sha256 == invoice.content_sha256
        assert len(invoice.line_items) == 2
        assert invoice.line_items[0].description == "A4 Copy Paper (80 GSM)"
        assert invoice.line_items[0].quantity == Decimal("60.0000")
        assert invoice.line_items[0].unit_price == Decimal("250.000000")
        assert invoice.line_items[0].total_amount == Decimal("15000.0000")
        assert invoice.line_items[1].description == "Black Gel Pens (Pack of 10)"

        consumption = session.scalar(
            select(POConsumption)
            .options(selectinload(POConsumption.lines))
            .where(POConsumption.invoice_id == invoice.id)
        )
        assert consumption is not None
        assert consumption.purchase_order_id == po.id
        assert consumption.processing_run_id == run.id
        assert consumption.amount == Decimal("24780.0000")
        assert consumption.source == ConsumptionSource.AUTO
        po_items = {item.description: item for item in po.items}
        consumed_lines = {line.po_item_id: line for line in consumption.lines}
        assert len(consumed_lines) == 2
        paper_item = po_items["A4 Copy Paper (80 GSM)"]
        pen_item = po_items["Black Gel Pens (Pack of 10)"]
        assert consumed_lines[paper_item.id].quantity == Decimal("60.0000")
        assert consumed_lines[paper_item.id].amount == Decimal("15000.0000")
        assert consumed_lines[paper_item.id].details == {"invoice_line_numbers": [1]}
        assert consumed_lines[pen_item.id].quantity == Decimal("50.0000")
        assert consumed_lines[pen_item.id].amount == Decimal("6000.0000")
        assert consumed_lines[pen_item.id].details == {"invoice_line_numbers": [2]}

        events = [(entry.stage, entry.event_type) for entry in run.audit_logs]
        for stage in STAGE_ORDER:
            assert (stage.value, "stage_started") in events
            assert (stage.value, "stage_completed") in events
        assert ("decision", "run_completed") in events
        started_stages = [
            entry.stage for entry in run.audit_logs if entry.event_type == "stage_started"
        ]
        assert started_stages == [stage.value for stage in STAGE_ORDER]
        assert all(entry.actor == "system" for entry in run.audit_logs)
        timestamps = [entry.timestamp for entry in run.audit_logs]
        assert timestamps == sorted(timestamps)

        extraction_completed = next(
            entry
            for entry in run.audit_logs
            if entry.stage == "extraction" and entry.event_type == "stage_completed"
        )
        assert extraction_completed.details["summary"]["method"] == "text"
        assert extraction_completed.details["summary"]["line_items_count"] == 2

        vendor_completed = next(
            entry
            for entry in run.audit_logs
            if entry.stage == "vendor_verification" and entry.event_type == "stage_completed"
        )
        assert vendor_completed.details["summary"]["result"]["method"] == "tax_id"
        assert vendor_completed.details["summary"]["result"]["matched_vendor"]["vendor_id"] == vendor.id

        po_completed = next(
            entry
            for entry in run.audit_logs
            if entry.stage == "po_matching" and entry.event_type == "stage_completed"
        )
        assert po_completed.details["summary"]["result"]["matched"] is True
        assert po_completed.details["summary"]["result"]["purchase_order"]["po_number"] == "PO-2026-001"

        decision_completed = next(
            entry
            for entry in run.audit_logs
            if entry.stage == "decision" and entry.event_type == "stage_completed"
        )
        assert decision_completed.details["summary"]["decision"] == "APPROVED"


def test_cumulative_po_consumption_blocks_third_invoice(seeded_factory, settings):
    invoices = {
        b"maintenance-30k": maintenance_invoice("INV-MAINT-3001", "30", "30000"),
        b"maintenance-40k": maintenance_invoice("INV-MAINT-3002", "40", "40000"),
        b"maintenance-50k": maintenance_invoice("INV-MAINT-3003", "50", "50000"),
    }
    queued = {
        content: queue_invoice(seeded_factory, content, filename=f"{content.decode()}.pdf")
        for content in invoices
    }

    outcomes = [
        process_run(
            queued[content][1],
            session_factory=seeded_factory,
            settings=settings,
            extractor=lambda data, _settings: extraction_for(data, invoices),
        )
        for content in (b"maintenance-30k", b"maintenance-40k", b"maintenance-50k")
    ]

    assert [outcome.status for outcome in outcomes] == [RunStatus.COMPLETED] * 3
    assert [outcome.decision for outcome in outcomes] == [
        Decision.APPROVED,
        Decision.APPROVED,
        Decision.REJECTED,
    ]

    with seeded_factory() as session:
        po = session.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == "PO-2026-100"))
        consumptions = list(
            session.scalars(
                select(POConsumption)
                .where(POConsumption.purchase_order_id == po.id)
                .order_by(POConsumption.id)
            )
        )
        assert len(consumptions) == 2
        assert [item.amount for item in consumptions] == [
            Decimal("30000.0000"),
            Decimal("40000.0000"),
        ]
        assert session.scalar(
            select(func.coalesce(func.sum(POConsumption.amount), 0)).where(
                POConsumption.purchase_order_id == po.id
            )
        ) == Decimal("70000.0000")

        first_invoice = session.get(Invoice, queued[b"maintenance-30k"][0])
        second_invoice = session.get(Invoice, queued[b"maintenance-40k"][0])
        third_invoice = session.get(Invoice, queued[b"maintenance-50k"][0])
        assert first_invoice.status == InvoiceStatus.APPROVED
        assert second_invoice.status == InvoiceStatus.APPROVED
        assert third_invoice.status == InvoiceStatus.REJECTED
        assert third_invoice.purchase_order_id == po.id
        assert session.scalar(
            select(POConsumption).where(POConsumption.invoice_id == third_invoice.id)
        ) is None

        third_run = load_run(session, queued[b"maintenance-50k"][1])
        assert third_run.reconciliation_data["balance"]["remaining_before"] == "30000.0000"
        assert third_run.reconciliation_data["balance"]["excess_amount"] == "20000.0000"
        assert third_run.reconciliation_data["balance"]["band"] == "beyond_tolerance"
        assert {
            finding.code for finding in third_run.findings
        } == {"PO_BALANCE_EXCEEDED", "PO_LINE_QUANTITY_EXCEEDED"}
        assert all(finding.policy == FindingPolicy.HARD_REJECT for finding in third_run.findings)
        assert third_run.explanation["values"]["purchase_order"]["remaining_before"] == "30000.0000"


def test_duplicate_invoice_number_from_same_vendor_is_rejected_without_double_consumption(
    seeded_factory, settings
):
    invoices = {
        b"duplicate-first": maintenance_invoice("INV-DUP-9001", "30", "30000"),
        b"duplicate-second": maintenance_invoice("INV-DUP-9001", "30", "30000"),
    }
    first_invoice_id, first_run_id = queue_invoice(seeded_factory, b"duplicate-first")
    second_invoice_id, second_run_id = queue_invoice(seeded_factory, b"duplicate-second")

    first = process_run(
        first_run_id,
        session_factory=seeded_factory,
        settings=settings,
        extractor=lambda data, _settings: extraction_for(data, invoices),
    )
    second = process_run(
        second_run_id,
        session_factory=seeded_factory,
        settings=settings,
        extractor=lambda data, _settings: extraction_for(data, invoices),
    )

    assert first.decision == Decision.APPROVED
    assert second.decision == Decision.REJECTED

    with seeded_factory() as session:
        consumptions = list(session.scalars(select(POConsumption)))
        assert len(consumptions) == 1
        assert consumptions[0].invoice_id == first_invoice_id
        assert consumptions[0].amount == Decimal("30000.0000")

        second_invoice = session.get(Invoice, second_invoice_id)
        assert second_invoice.status == InvoiceStatus.REJECTED
        assert session.scalar(
            select(POConsumption).where(POConsumption.invoice_id == second_invoice_id)
        ) is None

        second_run = load_run(session, second_run_id)
        assert [finding.code for finding in second_run.findings] == ["DUPLICATE_INVOICE_NUMBER"]
        finding = second_run.findings[0]
        assert finding.policy == FindingPolicy.HARD_REJECT
        assert finding.severity == FindingSeverity.CRITICAL
        assert finding.stage == ProcessingStage.DUPLICATE_DETECTION
        assert finding.details["existing_invoices"][0]["invoice_id"] == first_invoice_id
        assert finding.details["existing_invoices"][0]["previous_run_id"] == first_run_id
        assert second_run.duplicate_data["exact_duplicate"] is True
        assert second_run.decision_reason.startswith("Rejected due to 1 hard business-rule violation(s):")


def test_same_file_submission_is_rejected_as_exact_file_duplicate(seeded_factory, settings):
    content = b"same-pdf-bytes"
    extracted = maintenance_invoice("INV-FILE-7001", "30", "30000")
    first_invoice_id, first_run_id = queue_invoice(seeded_factory, content, filename="first.pdf")
    second_invoice_id, second_run_id = queue_invoice(seeded_factory, content, filename="copy.pdf")

    first = process_run(
        first_run_id,
        session_factory=seeded_factory,
        settings=settings,
        extractor=lambda _data, _settings: extracted.model_copy(deep=True),
    )
    second = process_run(
        second_run_id,
        session_factory=seeded_factory,
        settings=settings,
        extractor=lambda _data, _settings: extracted.model_copy(deep=True),
    )

    assert first.decision == Decision.APPROVED
    assert second.decision == Decision.REJECTED

    with seeded_factory() as session:
        assert session.scalar(select(func.count(POConsumption.id))) == 1
        assert session.scalar(
            select(POConsumption).where(POConsumption.invoice_id == first_invoice_id)
        ) is not None
        assert session.scalar(
            select(POConsumption).where(POConsumption.invoice_id == second_invoice_id)
        ) is None
        second_run = load_run(session, second_run_id)
        codes = {finding.code for finding in second_run.findings}
        assert codes == {"DUPLICATE_FILE", "DUPLICATE_INVOICE_NUMBER"}
        assert second_run.duplicate_data["exact_duplicate"] is True
        assert len(second_run.duplicate_data["exact_matches"]) == 2


def test_potential_duplicate_needs_review_and_does_not_consume_po(seeded_factory, settings):
    invoices = {
        b"review-a": maintenance_invoice("INV-AAA-2026-01", "30", "30000"),
        b"review-b": maintenance_invoice("INV-ZZZ-2026-99", "30", "30000"),
    }
    first_invoice_id, first_run_id = queue_invoice(seeded_factory, b"review-a")
    second_invoice_id, second_run_id = queue_invoice(seeded_factory, b"review-b")

    first = process_run(
        first_run_id,
        session_factory=seeded_factory,
        settings=settings,
        extractor=lambda data, _settings: extraction_for(data, invoices),
    )
    second = process_run(
        second_run_id,
        session_factory=seeded_factory,
        settings=settings,
        extractor=lambda data, _settings: extraction_for(data, invoices),
    )

    assert first.decision == Decision.APPROVED
    assert second.status == RunStatus.COMPLETED
    assert second.decision == Decision.NEEDS_REVIEW

    with seeded_factory() as session:
        assert session.scalar(select(func.count(POConsumption.id))) == 1
        assert session.scalar(
            select(POConsumption).where(POConsumption.invoice_id == first_invoice_id)
        ) is not None
        assert session.scalar(
            select(POConsumption).where(POConsumption.invoice_id == second_invoice_id)
        ) is None

        second_invoice = session.get(Invoice, second_invoice_id)
        po = session.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == "PO-2026-100"))
        assert second_invoice.status == InvoiceStatus.NEEDS_REVIEW
        assert second_invoice.vendor_id is not None
        assert second_invoice.purchase_order_id == po.id
        assert second_invoice.decided_at is not None

        second_run = load_run(session, second_run_id)
        assert [finding.code for finding in second_run.findings] == ["POTENTIAL_DUPLICATE"]
        finding = second_run.findings[0]
        assert finding.policy == FindingPolicy.REVIEW_OVERRIDEABLE
        assert finding.details["candidates"][0]["invoice_id"] == first_invoice_id
        assert "same_vendor_same_amount_close_date" in finding.details["candidates"][0]["reasons"]
        assert second_run.duplicate_data["potential_duplicate"] is True
        assert second_run.explanation["summary"] == {
            "hard_reject": 0,
            "review_blocking": 0,
            "review_overrideable": 1,
            "info": 0,
            "total": 1,
        }
        assert second_run.decision_reason.startswith("Manual review required.")
        assert "documented reason" in second_run.next_action


def test_extraction_failure_marks_run_and_invoice_failed_with_audit(seeded_factory, settings):
    invoice_id, run_id = queue_invoice(seeded_factory, b"not-a-pdf", filename="corrupt.pdf")

    def failing_extractor(_content, _settings):
        raise ExtractionError("UNREADABLE_PDF", "The uploaded PDF could not be read.")

    outcome = process_run(
        run_id,
        session_factory=seeded_factory,
        settings=settings,
        extractor=failing_extractor,
    )

    assert outcome.status == RunStatus.FAILED
    assert outcome.decision is None
    assert outcome.reason == "The uploaded PDF could not be read."

    with seeded_factory() as session:
        run = load_run(session, run_id)
        invoice = run.invoice
        assert run.status == RunStatus.FAILED
        assert run.completed_at is not None
        assert run.decision is None
        assert run.decision_reason == "The uploaded PDF could not be read."
        assert "No approval was granted" in run.next_action
        assert run.started_at is not None
        assert invoice.status == InvoiceStatus.FAILED
        assert invoice.decided_at is None
        assert invoice.vendor_id is None
        assert invoice.purchase_order_id is None
        assert session.scalar(select(func.count(POConsumption.id))) == 0

        assert len(run.findings) == 1
        finding = run.findings[0]
        assert finding.stage == ProcessingStage.EXTRACTION
        assert finding.code == "EXTRACTION_FAILED"
        assert finding.policy == FindingPolicy.HARD_REJECT
        assert finding.severity == FindingSeverity.CRITICAL
        assert finding.details == {
            "error_code": "UNREADABLE_PDF",
            "error_type": "ExtractionError",
        }

        events = [(entry.stage, entry.event_type) for entry in run.audit_logs]
        assert ("upload", "stage_started") in events
        assert ("upload", "stage_completed") in events
        assert ("extraction", "stage_started") in events
        assert ("extraction", "stage_failed") in events
        assert ("extraction", "stage_completed") not in events
        assert all(entry.stage in {"upload", "extraction"} for entry in run.audit_logs)
        failure_event = next(entry for entry in run.audit_logs if entry.event_type == "stage_failed")
        assert failure_event.stage == "extraction"
        assert failure_event.details["error_code"] == "UNREADABLE_PDF"
        assert failure_event.details["error_type"] == "ExtractionError"
        assert failure_event.details["message"] == "The uploaded PDF could not be read."


def test_completed_run_is_not_processed_twice(seeded_factory, settings):
    extracted = maintenance_invoice("INV-ONCE-6001", "30", "30000")
    invoice_id, run_id = queue_invoice(seeded_factory, b"idempotent")

    first = process_run(
        run_id,
        session_factory=seeded_factory,
        settings=settings,
        extractor=lambda _data, _settings: extracted.model_copy(deep=True),
    )
    with seeded_factory() as session:
        first_audit_count = session.scalar(
            select(func.count(AuditLog.id)).where(AuditLog.processing_run_id == run_id)
        )
        first_finding_count = session.scalar(
            select(func.count(Finding.id)).where(Finding.processing_run_id == run_id)
        )
        first_consumption_count = session.scalar(select(func.count(POConsumption.id)))

    second = process_run(
        run_id,
        session_factory=seeded_factory,
        settings=settings,
        extractor=lambda _data, _settings: (_ for _ in ()).throw(AssertionError("should not extract")),
    )

    assert first.decision == Decision.APPROVED
    assert second == first
    with seeded_factory() as session:
        assert session.scalar(
            select(func.count(AuditLog.id)).where(AuditLog.processing_run_id == run_id)
        ) == first_audit_count
        assert session.scalar(
            select(func.count(Finding.id)).where(Finding.processing_run_id == run_id)
        ) == first_finding_count
        assert session.scalar(select(func.count(POConsumption.id))) == first_consumption_count == 1
        assert session.get(Invoice, invoice_id).status == InvoiceStatus.APPROVED
