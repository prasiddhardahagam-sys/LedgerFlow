from __future__ import annotations

from contextlib import contextmanager
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import get_api_settings, get_db
from app.database.seed import seed_database
from app.main import app
from app.models import ProcessingRun, RunStatus


@contextmanager
def _client(db_session_factory, api_settings):
    def override_db():
        with db_session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_api_settings] = lambda: api_settings
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def _settings(settings, *, allow: bool = True, token: str | None = "reset-secret"):
    return settings.model_copy(
        update={
            "sync_processing": True,
            "allow_demo_reset": allow,
            "demo_reset_token": token,
        }
    )


def _seed(db_session_factory):
    with db_session_factory() as session:
        seed_database(session)


def _upload_and_process(client: TestClient, sample_dir, filename: str):
    content = (sample_dir / filename).read_bytes()
    uploaded = client.post(
        "/api/invoices/upload",
        files={"file": (filename, content, "application/pdf")},
    )
    assert uploaded.status_code == 201, uploaded.text
    invoice_id = uploaded.json()["invoice"]["id"]
    processed = client.post(f"/api/invoices/{invoice_id}/process")
    assert processed.status_code == 200, processed.text
    return invoice_id, uploaded.json()["run"]["id"]


def test_demo_reset_is_disabled_by_default(settings, db_session_factory):
    api_settings = _settings(settings, allow=False)
    with _client(db_session_factory, api_settings) as client:
        response = client.post(
            "/api/demo/reset",
            json={"confirm": "RESET"},
            headers={"X-Demo-Reset-Token": "reset-secret"},
        )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "DEMO_RESET_DISABLED"


def test_demo_reset_requires_configured_token(settings, db_session_factory):
    api_settings = _settings(settings, allow=True, token=None)
    with _client(db_session_factory, api_settings) as client:
        response = client.post(
            "/api/demo/reset",
            json={"confirm": "RESET"},
            headers={"X-Demo-Reset-Token": "reset-secret"},
        )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DEMO_RESET_NOT_CONFIGURED"


def test_demo_reset_rejects_missing_or_wrong_password(settings, db_session_factory, sample_dir):
    _seed(db_session_factory)
    api_settings = _settings(settings)
    with _client(db_session_factory, api_settings) as client:
        _upload_and_process(client, sample_dir, "01_clean_invoice_sunrise.pdf")

        missing = client.post("/api/demo/reset", json={"confirm": "RESET"})
        wrong = client.post(
            "/api/demo/reset",
            json={"confirm": "RESET"},
            headers={"X-Demo-Reset-Token": "wrong-password"},
        )
        invalid_confirm = client.post(
            "/api/demo/reset",
            json={"confirm": "yes"},
            headers={"X-Demo-Reset-Token": "reset-secret"},
        )

        assert missing.status_code == 403
        assert missing.json()["error"]["code"] == "INVALID_DEMO_RESET_TOKEN"
        assert wrong.status_code == 403
        assert wrong.json()["error"]["code"] == "INVALID_DEMO_RESET_TOKEN"
        assert invalid_confirm.status_code == 422
        assert client.get("/api/invoices").json()["total"] == 1


def test_demo_reset_clears_invoices_and_preserves_master_data(
    settings, db_session_factory, sample_dir
):
    _seed(db_session_factory)
    api_settings = _settings(settings)
    with _client(db_session_factory, api_settings) as client:
        _upload_and_process(client, sample_dir, "01_clean_invoice_sunrise.pdf")

        content = (sample_dir / "02_clean_invoice_horizon.pdf").read_bytes()
        queued = client.post(
            "/api/invoices/upload",
            files={"file": ("02_clean_invoice_horizon.pdf", content, "application/pdf")},
        )
        assert queued.status_code == 201
        before = client.get("/api/purchase-orders").json()["items"]
        before_po = next(item for item in before if item["po_number"] == "PO-2026-001")
        assert Decimal(before_po["consumed_amount"]) == Decimal("24780")

        response = client.post(
            "/api/demo/reset",
            json={"confirm": "RESET"},
            headers={"X-Demo-Reset-Token": "reset-secret"},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "reset"
        assert body["confirmed"] == "RESET"
        assert body["cleared"]["invoices"] == 2
        assert body["cleared"]["po_consumptions"] == 1
        assert body["preserved"] == {
            "vendors": 5,
            "purchase_orders": 6,
            "purchase_order_items": 8,
        }

        dashboard = client.get("/api/dashboard").json()
        assert dashboard["total_invoices"] == 0
        assert dashboard["approved_invoices"] == 0
        assert dashboard["needs_review_invoices"] == 0
        assert dashboard["review_queue_count"] == 0
        assert client.get("/api/invoices").json()["total"] == 0

        orders = client.get("/api/purchase-orders").json()["items"]
        assert len(orders) == 6
        assert all(Decimal(item["consumed_amount"]) == Decimal("0") for item in orders)
        restored = next(item for item in orders if item["po_number"] == "PO-2026-001")
        assert Decimal(restored["remaining_amount"]) == Decimal("36580")
        assert client.get("/api/vendors").json()["total"] == 5


def test_demo_reset_refuses_while_a_run_is_running(settings, db_session_factory, sample_dir):
    _seed(db_session_factory)
    api_settings = _settings(settings)
    with _client(db_session_factory, api_settings) as client:
        content = (sample_dir / "01_clean_invoice_sunrise.pdf").read_bytes()
        uploaded = client.post(
            "/api/invoices/upload",
            files={"file": ("01_clean_invoice_sunrise.pdf", content, "application/pdf")},
        )
        assert uploaded.status_code == 201
        run_id = uploaded.json()["run"]["id"]
        with db_session_factory() as session:
            run = session.scalar(select(ProcessingRun).where(ProcessingRun.id == run_id))
            assert run is not None
            run.status = RunStatus.RUNNING
            session.commit()

        response = client.post(
            "/api/demo/reset",
            json={"confirm": "RESET"},
            headers={"X-Demo-Reset-Token": "reset-secret"},
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "DEMO_RESET_IN_PROGRESS"
        assert client.get("/api/invoices").json()["total"] == 1
