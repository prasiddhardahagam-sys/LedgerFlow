from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.deps import get_api_settings, get_db
from app.database.seed import seed_database
from app.main import app
from app.models import POConsumption, ReviewDecision


@pytest.fixture
def api_settings(settings):
    return settings.model_copy(update={"sync_processing": True})


@pytest.fixture
def api_client(db_session_factory, api_settings):
    def override_db():
        with db_session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_api_settings] = lambda: api_settings
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def seeded_client(api_client, db_session_factory):
    with db_session_factory() as session:
        seed_database(session)
    yield api_client


def sample_bytes(sample_dir: Path, filename: str) -> bytes:
    return (sample_dir / filename).read_bytes()


def upload_pdf(
    client: TestClient,
    content: bytes,
    filename: str = "invoice.pdf",
    content_type: str = "application/pdf",
):
    return client.post(
        "/api/invoices/upload",
        files={"file": (filename, content, content_type)},
    )


def upload_and_process(client: TestClient, content: bytes, filename: str) -> tuple[int, int, dict]:
    uploaded = upload_pdf(client, content, filename)
    assert uploaded.status_code == 201, uploaded.text
    uploaded_body = uploaded.json()
    invoice_id = uploaded_body["invoice"]["id"]
    run_id = uploaded_body["run"]["id"]
    processed = client.post(f"/api/invoices/{invoice_id}/process")
    assert processed.status_code == 200, processed.text
    return invoice_id, run_id, processed.json()


def parse_sse(text: str) -> list[dict]:
    events: list[dict] = []
    for block in text.split("\n\n"):
        if not block.strip() or block.lstrip().startswith(":"):
            continue
        item: dict = {}
        for line in block.splitlines():
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            item[key] = value.lstrip()
        events.append(item)
    return events


def test_upload_process_and_inspect_complete_invoice_flow(seeded_client, sample_dir, db_session_factory):
    content = sample_bytes(sample_dir, "01_clean_invoice_sunrise.pdf")

    upload_response = upload_pdf(seeded_client, content, "01_clean_invoice_sunrise.pdf")
    assert upload_response.status_code == 201
    upload = upload_response.json()
    invoice_id = upload["invoice"]["id"]
    run_id = upload["run"]["id"]
    assert upload["invoice"]["status"] == "UPLOADED"
    assert upload["run"]["status"] == "QUEUED"
    assert upload["invoice"]["document_url"] == f"/api/invoices/{invoice_id}/document"
    assert upload["invoice"]["latest_run"]["id"] == run_id
    assert len(upload["invoice"]["content_sha256"]) == 64

    document_response = seeded_client.get(f"/api/invoices/{invoice_id}/document")
    assert document_response.status_code == 200
    assert document_response.content == content
    assert document_response.headers["content-type"].startswith("application/pdf")

    process_response = seeded_client.post(f"/api/invoices/{invoice_id}/process")
    assert process_response.status_code == 200
    processed = process_response.json()
    assert processed["synchronous"] is True
    run = processed["run"]
    assert run["status"] == "COMPLETED"
    assert run["decision"] == "APPROVED"
    assert run["attempt"] == 1
    assert len(run["stages"]) == 8
    assert all(stage["status"] == "completed" for stage in run["stages"])
    assert [stage["stage"] for stage in run["stages"]] == [
        "upload",
        "extraction",
        "validation",
        "vendor_verification",
        "po_matching",
        "duplicate_detection",
        "reconciliation",
        "decision",
    ]
    assert all(stage["duration_ms"] is not None for stage in run["stages"])
    event_types = [event["event_type"] for event in run["audit_events"]]
    assert event_types.count("stage_started") == 8
    assert event_types.count("stage_completed") == 8
    assert event_types[-1] == "run_completed"
    assert run["findings"] == []
    assert run["extraction_data"]["invoice_number"]["value"] == "INV-SUN-2026-1001"
    assert run["explanation"]["decision"] == "APPROVED"

    invoice_response = seeded_client.get(f"/api/invoices/{invoice_id}")
    assert invoice_response.status_code == 200
    invoice = invoice_response.json()
    assert invoice["status"] == "APPROVED"
    assert invoice["invoice_number"] == "INV-SUN-2026-1001"
    assert invoice["vendor"]["name"] == "Sunrise Office Supplies Pvt Ltd"
    assert invoice["purchase_order"]["po_number"] == "PO-2026-001"
    assert invoice["document"]["filename"] == "01_clean_invoice_sunrise.pdf"
    assert len(invoice["line_items"]) == 2
    assert invoice["latest_run"]["id"] == run_id
    assert invoice["processing_history"][0]["id"] == run_id
    assert invoice["review_decisions"] == []
    assert Decimal(invoice["consumption"]["amount"]) == Decimal("24780")
    assert len(invoice["consumption"]["lines"]) == 2
    assert Decimal(invoice["purchase_order"]["consumed_amount"]) == Decimal("24780")
    assert Decimal(invoice["purchase_order"]["remaining_amount"]) == Decimal("11800")

    run_response = seeded_client.get(f"/api/runs/{run_id}")
    assert run_response.status_code == 200
    assert run_response.json()["decision"] == "APPROVED"

    list_response = seeded_client.get("/api/invoices", params={"status": "APPROVED"})
    assert list_response.status_code == 200
    listed = list_response.json()
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == invoice_id
    assert listed["items"][0]["latest_run"]["status"] == "COMPLETED"

    sse_response = seeded_client.get(f"/api/runs/{run_id}/events")
    assert sse_response.status_code == 200
    assert sse_response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(sse_response.text)
    assert len(events) == len(run["audit_events"])
    assert events[-1]["event"] == "run_completed"
    assert [int(event["id"]) for event in events] == sorted(int(event["id"]) for event in events)
    midpoint = events[len(events) // 2]
    replay = seeded_client.get(
        f"/api/runs/{run_id}/events",
        headers={"Last-Event-ID": midpoint["id"]},
    )
    replay_events = parse_sse(replay.text)
    assert all(int(event["id"]) > int(midpoint["id"]) for event in replay_events)
    assert replay_events[-1]["event"] == "run_completed"

    po_response = seeded_client.get("/api/purchase-orders")
    assert po_response.status_code == 200
    po_list = po_response.json()
    sunrise_po = next(item for item in po_list["items"] if item["po_number"] == "PO-2026-001")
    assert Decimal(sunrise_po["consumed_amount"]) == Decimal("24780")
    assert Decimal(sunrise_po["remaining_amount"]) == Decimal("11800")
    assert len(sunrise_po["items"]) == 2

    po_detail_response = seeded_client.get(f"/api/purchase-orders/{sunrise_po['id']}")
    assert po_detail_response.status_code == 200
    po_detail = po_detail_response.json()
    paper = next(item for item in po_detail["items"] if item["line_number"] == 1)
    pens = next(item for item in po_detail["items"] if item["line_number"] == 2)
    assert Decimal(paper["consumed_quantity"]) == Decimal("60")
    assert Decimal(paper["remaining_quantity"]) == Decimal("40")
    assert Decimal(pens["consumed_quantity"]) == Decimal("50")
    assert Decimal(pens["remaining_quantity"]) == Decimal("0")
    assert len(po_detail["consumptions"]) == 1
    assert po_detail["consumptions"][0]["invoice_id"] == invoice_id

    vendors_response = seeded_client.get("/api/vendors")
    assert vendors_response.status_code == 200
    vendors = vendors_response.json()
    assert vendors["total"] == 5
    sunrise_vendor = next(vendor for vendor in vendors["items"] if vendor["id"] == 1)
    assert sunrise_vendor["purchase_orders_count"] == 2

    dashboard = seeded_client.get("/api/dashboard").json()
    assert dashboard["total_invoices"] == 1
    assert dashboard["approved_invoices"] == 1
    assert dashboard["needs_review_invoices"] == 0
    assert dashboard["rejected_invoices"] == 0
    assert Decimal(dashboard["approved_total_amount"]) == Decimal("24780")
    assert dashboard["recent_activity"]
    assert dashboard["recent_activity"][0]["invoice_id"] == invoice_id

    review_queue = seeded_client.get("/api/review-queue").json()
    assert review_queue == {"items": [], "total": 0}

    with db_session_factory() as session:
        assert session.scalar(select(func.count(POConsumption.id))) == 1

    reprocess = seeded_client.post(f"/api/invoices/{invoice_id}/process")
    assert reprocess.status_code == 409
    assert reprocess.json()["error"]["code"] == "INVOICE_ALREADY_DECIDED"


def test_background_processing_returns_queued_run_then_completes(
    seeded_client, sample_dir, api_settings
):
    app.dependency_overrides[get_api_settings] = lambda: api_settings.model_copy(
        update={"sync_processing": False}
    )
    uploaded = upload_pdf(
        seeded_client,
        sample_bytes(sample_dir, "01_clean_invoice_sunrise.pdf"),
        "01_clean_invoice_sunrise.pdf",
    )
    assert uploaded.status_code == 201
    invoice_id = uploaded.json()["invoice"]["id"]
    run_id = uploaded.json()["run"]["id"]

    process_response = seeded_client.post(f"/api/invoices/{invoice_id}/process")
    assert process_response.status_code == 202
    body = process_response.json()
    assert body["synchronous"] is False
    assert body["run"]["status"] == "QUEUED"

    run = seeded_client.get(f"/api/runs/{run_id}").json()
    assert run["status"] == "COMPLETED"
    assert run["decision"] == "APPROVED"
    invoice = seeded_client.get(f"/api/invoices/{invoice_id}").json()
    assert invoice["status"] == "APPROVED"


def test_upload_validation_errors_do_not_create_invoices(seeded_client):
    bad_extension = upload_pdf(seeded_client, b"%PDF-1.7\n", "invoice.txt")
    assert bad_extension.status_code == 415
    assert bad_extension.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"

    bad_mime = upload_pdf(seeded_client, b"%PDF-1.7\n", "invoice.pdf", "text/plain")
    assert bad_mime.status_code == 415
    assert bad_mime.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"

    not_pdf = upload_pdf(seeded_client, b"this is not a pdf", "invoice.pdf")
    assert not_pdf.status_code == 422
    assert not_pdf.json()["error"]["code"] == "INVALID_PDF"

    empty = upload_pdf(seeded_client, b"", "empty.pdf")
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "EMPTY_FILE"

    too_large = upload_pdf(
        seeded_client,
        b"%PDF-" + (b"0" * (10 * 1024 * 1024)),
        "huge.pdf",
    )
    assert too_large.status_code == 413
    assert too_large.json()["error"]["code"] == "FILE_TOO_LARGE"

    invoices = seeded_client.get("/api/invoices").json()
    assert invoices["total"] == 0


def test_malformed_pdf_flow_fails_visibly_and_retry_creates_new_attempt(seeded_client):
    corrupt = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog /Pages 99 0 R >>\nendobj\ncorrupt"
    invoice_id, first_run_id, processed = upload_and_process(
        seeded_client, corrupt, "corrupt.pdf"
    )
    first = processed["run"]
    assert first["id"] == first_run_id
    assert first["status"] == "FAILED"
    assert first["decision"] is None
    assert first["decision_reason"]
    assert first["attempt"] == 1
    extraction_stage = next(stage for stage in first["stages"] if stage["stage"] == "extraction")
    assert extraction_stage["status"] == "failed"
    assert extraction_stage["error"]
    failed_events = [event for event in first["audit_events"] if event["event_type"] == "stage_failed"]
    assert len(failed_events) == 1
    assert failed_events[0]["stage"] == "extraction"
    assert any(
        finding["code"] == "EXTRACTION_FAILED" for finding in first["findings"]
    )

    invoice = seeded_client.get(f"/api/invoices/{invoice_id}").json()
    assert invoice["status"] == "FAILED"
    assert invoice["consumption"] is None
    assert seeded_client.get("/api/dashboard").json()["failed_invoices"] == 1

    retry_response = seeded_client.post(f"/api/invoices/{invoice_id}/process")
    assert retry_response.status_code == 200
    retry_run = retry_response.json()["run"]
    assert retry_run["id"] != first_run_id
    assert retry_run["attempt"] == 2
    assert retry_run["trigger"] == "RETRY"
    assert retry_run["status"] == "FAILED"


def test_manual_review_approves_overrideable_finding_with_audit_and_consumption(
    seeded_client, sample_dir, db_session_factory
):
    invoice_id, run_id, processed = upload_and_process(
        seeded_client,
        sample_bytes(sample_dir, "07_price_variance_within_10pct.pdf"),
        "07_price_variance_within_10pct.pdf",
    )
    run = processed["run"]
    assert run["status"] == "COMPLETED"
    assert run["decision"] == "NEEDS_REVIEW"
    variance = next(finding for finding in run["findings"] if finding["code"] == "UNIT_PRICE_VARIANCE")
    assert variance["policy"] == "REVIEW_OVERRIDEABLE"
    assert processed["run"]["explanation"]["decision"] == "NEEDS_REVIEW"

    queue = seeded_client.get("/api/review-queue").json()
    assert queue["total"] == 1
    queued = queue["items"][0]
    assert queued["id"] == invoice_id
    assert queued["can_approve"] is True
    assert queued["review_overrideable_count"] == 1
    assert any(finding["code"] == "UNIT_PRICE_VARIANCE" for finding in queued["findings"])

    mentioned = seeded_client.post(
        f"/api/invoices/{invoice_id}/review",
        json={
            "reviewer_name": "Asha Reviewer",
            "decision": "APPROVED",
            "reason": "Supplier price rise was approved verbally and is within the materiality threshold.",
        },
    )
    assert mentioned.status_code == 200, mentioned.text
    body = mentioned.json()
    assert body["invoice"]["status"] == "APPROVED"
    assert body["review"]["decision"] == "APPROVED"
    assert body["review"]["reviewer_name"] == "Asha Reviewer"
    assert body["review"]["overridden_findings"]
    assert body["review"]["overridden_findings"][0]["code"] == "UNIT_PRICE_VARIANCE"
    assert body["review"]["evaluation"]["decision"] == "NEEDS_REVIEW"

    invoice = seeded_client.get(f"/api/invoices/{invoice_id}").json()
    assert invoice["status"] == "APPROVED"
    assert len(invoice["review_decisions"]) == 1
    assert Decimal(invoice["consumption"]["amount"]) == Decimal("3776")
    assert invoice["review_decisions"][0]["processing_run_id"] == run_id

    run_after = seeded_client.get(f"/api/runs/{run_id}").json()
    review_events = [event for event in run_after["audit_events"] if event["event_type"] == "manual_review"]
    assert len(review_events) == 1
    assert review_events[0]["actor"] == "Asha Reviewer"
    assert review_events[0]["stage"] == "review"
    assert review_events[0]["details"]["decision"] == "APPROVED"
    assert review_events[0]["details"]["overridden_findings"]

    po_list = seeded_client.get("/api/purchase-orders").json()
    sunrise_po = next(item for item in po_list["items"] if item["po_number"] == "PO-2026-001")
    assert Decimal(sunrise_po["consumed_amount"]) == Decimal("3776")
    assert Decimal(sunrise_po["remaining_amount"]) == Decimal("32804")

    with db_session_factory() as session:
        assert session.scalar(select(func.count(POConsumption.id))) == 1
        assert session.scalar(select(func.count(ReviewDecision.id))) == 1

    repeat = seeded_client.post(
        f"/api/invoices/{invoice_id}/review",
        json={
            "reviewer_name": "Asha Reviewer",
            "decision": "REJECTED",
            "reason": "Trying to review a decided invoice.",
        },
    )
    assert repeat.status_code == 409
    assert repeat.json()["error"]["code"] == "INVOICE_NOT_REVIEWABLE"

    dashboard = seeded_client.get("/api/dashboard").json()
    assert dashboard["approved_invoices"] == 1
    assert dashboard["needs_review_invoices"] == 0
    assert Decimal(dashboard["approved_total_amount"]) == Decimal("3776")


def test_manual_review_blocks_approval_of_blocking_finding_but_allows_rejection(
    seeded_client, sample_dir, db_session_factory
):
    invoice_id, run_id, processed = upload_and_process(
        seeded_client,
        sample_bytes(sample_dir, "16_missing_po_ambiguous_sunrise.pdf"),
        "16_missing_po_ambiguous_sunrise.pdf",
    )
    assert processed["run"]["decision"] == "NEEDS_REVIEW"
    blocking_codes = [
        finding["code"]
        for finding in processed["run"]["findings"]
        if finding["policy"] == "REVIEW_BLOCKING"
    ]
    assert any(code.startswith("PO_") for code in blocking_codes)

    queue = seeded_client.get("/api/review-queue").json()
    assert queue["total"] == 1
    assert queue["items"][0]["can_approve"] is False
    assert queue["items"][0]["review_blocking_count"] >= 1

    blocked = seeded_client.post(
        f"/api/invoices/{invoice_id}/review",
        json={
            "reviewer_name": "Asha Reviewer",
            "decision": "APPROVED",
            "reason": "Attempting to approve despite unresolved blocking findings.",
        },
    )
    assert blocked.status_code == 409
    error = blocked.json()["error"]
    assert error["code"] == "REVIEW_APPROVAL_BLOCKED"
    assert error["details"]["review_blocking_findings"]

    unchanged = seeded_client.get(f"/api/invoices/{invoice_id}").json()
    assert unchanged["status"] == "NEEDS_REVIEW"
    assert unchanged["review_decisions"] == []
    assert unchanged["consumption"] is None

    rejected = seeded_client.post(
        f"/api/invoices/{invoice_id}/review",
        json={
            "reviewer_name": "Asha Reviewer",
            "decision": "REJECTED",
            "reason": "The purchase order reference is ambiguous; returning the invoice to the vendor.",
        },
    )
    assert rejected.status_code == 200, rejected.text
    body = rejected.json()
    assert body["invoice"]["status"] == "REJECTED"
    assert body["review"]["decision"] == "REJECTED"
    assert body["review"]["overridden_findings"] is None
    assert seeded_client.get(f"/api/invoices/{invoice_id}").json()["consumption"] is None
    assert seeded_client.get("/api/review-queue").json()["total"] == 0
    assert seeded_client.get("/api/dashboard").json()["rejected_invoices"] == 1

    with db_session_factory() as session:
        assert session.scalar(select(func.count(POConsumption.id))) == 0
        assert session.scalar(select(func.count(ReviewDecision.id))) == 1
        decisions = list(session.scalars(select(ReviewDecision)))
        assert decisions[0].processing_run_id == run_id
        assert decisions[0].reason.startswith("The purchase order reference is ambiguous")


def test_manual_review_correction_re_evaluates_and_resolves_blocking_finding(
    seeded_client, sample_dir
):
    invoice_id, run_id, processed = upload_and_process(
        seeded_client,
        sample_bytes(sample_dir, "09_amount_mismatch_total.pdf"),
        "09_amount_mismatch_total.pdf",
    )
    original_run = processed["run"]
    assert original_run["decision"] == "NEEDS_REVIEW"
    mismatch = next(
        finding for finding in original_run["findings"] if finding["code"] == "INVOICE_TOTAL_MISMATCH"
    )
    assert mismatch["policy"] == "REVIEW_BLOCKING"

    without_correction = seeded_client.post(
        f"/api/invoices/{invoice_id}/review",
        json={
            "reviewer_name": "Asha Reviewer",
            "decision": "APPROVED",
            "reason": "Trying to approve without fixing the total.",
        },
    )
    assert without_correction.status_code == 409

    corrected = seeded_client.post(
        f"/api/invoices/{invoice_id}/review",
        json={
            "reviewer_name": "Asha Reviewer",
            "decision": "APPROVED",
            "reason": "Total corrected to printed subtotal plus tax.",
            "corrections": {"total_amount": "3658.00"},
        },
    )
    assert corrected.status_code == 200, corrected.text
    body = corrected.json()
    assert body["invoice"]["status"] == "APPROVED"
    assert Decimal(body["invoice"]["total_amount"]) == Decimal("3658")
    assert body["review"]["corrections"] == {"total_amount": "3658.00"}
    assert body["review"]["evaluation"]["decision"] == "APPROVED"
    assert body["review"]["evaluation"]["corrections_applied"] == {"total_amount": "3658.00"}
    assert body["review"]["processing_run_id"] == run_id

    invoice = seeded_client.get(f"/api/invoices/{invoice_id}").json()
    assert invoice["status"] == "APPROVED"
    assert Decimal(invoice["total_amount"]) == Decimal("3658")
    assert Decimal(invoice["consumption"]["amount"]) == Decimal("3658")

    run = seeded_client.get(f"/api/runs/{run_id}").json()
    event = next(event for event in run["audit_events"] if event["event_type"] == "manual_review")
    assert event["details"]["corrections"] == {"total_amount": "3658.00"}
    assert event["details"]["evaluation"]["decision"] == "APPROVED"


def test_purchase_order_creation_validation_and_detail(seeded_client):
    payload = {
        "po_number": "PO-2026-900",
        "vendor_id": 1,
        "currency": "inr",
        "tax_amount": "180.00",
        "items": [
            {
                "description": "Custom packaging",
                "quantity": "2",
                "unit_price": "500",
            }
        ],
    }
    created = seeded_client.post("/api/purchase-orders", json=payload)
    assert created.status_code == 201, created.text
    po = created.json()
    assert po["po_number"] == "PO-2026-900"
    assert po["normalized_po_number"] == "PO2026900"
    assert po["currency"] == "INR"
    assert po["status"] == "APPROVED"
    assert Decimal(po["subtotal"]) == Decimal("1000")
    assert Decimal(po["tax_amount"]) == Decimal("180")
    assert Decimal(po["total_amount"]) == Decimal("1180")
    assert Decimal(po["consumed_amount"]) == Decimal("0")
    assert Decimal(po["remaining_amount"]) == Decimal("1180")
    assert len(po["items"]) == 1
    assert Decimal(po["items"][0]["total_amount"]) == Decimal("1000")
    assert po["consumptions"] == []

    detail = seeded_client.get(f"/api/purchase-orders/{po['id']}")
    assert detail.status_code == 200
    assert detail.json()["po_number"] == "PO-2026-900"

    duplicate = seeded_client.post(
        "/api/purchase-orders",
        json={**payload, "po_number": "PO 2026/900"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "PO_NUMBER_EXISTS"

    missing_vendor = seeded_client.post(
        "/api/purchase-orders", json={**payload, "po_number": "PO-2026-901", "vendor_id": 9999}
    )
    assert missing_vendor.status_code == 404
    assert missing_vendor.json()["error"]["code"] == "VENDOR_NOT_FOUND"

    bad_total = seeded_client.post(
        "/api/purchase-orders", json={**payload, "po_number": "PO-2026-902", "total_amount": "1000"}
    )
    assert bad_total.status_code == 422
    assert bad_total.json()["error"]["code"] == "PO_TOTAL_MISMATCH"

    bad_item_total = seeded_client.post(
        "/api/purchase-orders",
        json={
            **payload,
            "po_number": "PO-2026-903",
            "tax_amount": "0",
            "items": [
                {
                    "description": "Custom packaging",
                    "quantity": "2",
                    "unit_price": "500",
                    "total_amount": "900",
                }
            ],
        },
    )
    assert bad_item_total.status_code == 422
    assert bad_item_total.json()["error"]["code"] == "PO_ITEM_TOTAL_MISMATCH"

    listed = seeded_client.get("/api/purchase-orders", params={"vendor_id": 1}).json()
    assert listed["total"] == 3
    assert any(item["po_number"] == "PO-2026-900" for item in listed["items"])

    vendors = seeded_client.get("/api/vendors").json()
    sunrise = next(vendor for vendor in vendors["items"] if vendor["id"] == 1)
    assert sunrise["purchase_orders_count"] == 3


def test_not_found_and_validation_errors(seeded_client):
    missing_invoice = seeded_client.get("/api/invoices/9999")
    assert missing_invoice.status_code == 404
    assert missing_invoice.json()["error"]["code"] == "INVOICE_NOT_FOUND"

    missing_document = seeded_client.get("/api/invoices/9999/document")
    assert missing_document.status_code == 404
    assert missing_document.json()["error"]["code"] == "INVOICE_NOT_FOUND"

    missing_run = seeded_client.get("/api/runs/9999")
    assert missing_run.status_code == 404
    assert missing_run.json()["error"]["code"] == "RUN_NOT_FOUND"

    missing_events = seeded_client.get("/api/runs/9999/events")
    assert missing_events.status_code == 404

    missing_po = seeded_client.get("/api/purchase-orders/9999")
    assert missing_po.status_code == 404
    assert missing_po.json()["error"]["code"] == "PURCHASE_ORDER_NOT_FOUND"

    missing_review_invoice = seeded_client.post(
        "/api/invoices/9999/review",
        json={
            "reviewer_name": "Asha Reviewer",
            "decision": "APPROVED",
            "reason": "No such invoice.",
        },
    )
    assert missing_review_invoice.status_code == 404

    invalid_review = seeded_client.post(
        "/api/invoices/1/review",
        json={
            "reviewer_name": "Asha Reviewer",
            "decision": "NEEDS_REVIEW",
            "reason": "Invalid terminal review action.",
        },
    )
    assert invalid_review.status_code == 422

    invalid_po = seeded_client.post("/api/purchase-orders", json={"po_number": "X"})
    assert invalid_po.status_code == 422


def test_invalid_sse_cursor_is_rejected(seeded_client, sample_dir):
    _, run_id, _ = upload_and_process(
        seeded_client,
        sample_bytes(sample_dir, "01_clean_invoice_sunrise.pdf"),
        "01_clean_invoice_sunrise.pdf",
    )
    response = seeded_client.get(
        f"/api/runs/{run_id}/events",
        headers={"Last-Event-ID": "not-an-integer"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_LAST_EVENT_ID"

    negative = seeded_client.get(f"/api/runs/{run_id}/events", params={"after_id": -1})
    assert negative.status_code == 422
