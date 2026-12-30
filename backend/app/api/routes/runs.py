from __future__ import annotations

import asyncio
import json
import time

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_db, session_factory_for
from app.api.serializers import audit_event_dict, run_detail
from app.core.exceptions import BadRequestError, NotFoundError
from app.models import AuditLog, ProcessingRun, RunStatus

router = APIRouter(tags=["runs"])

TERMINAL_EVENTS = {"run_completed", "stage_failed"}
TERMINAL_RUN_STATUSES = {RunStatus.COMPLETED.value, RunStatus.FAILED.value}
SSE_POLL_SECONDS = 0.4
SSE_HEARTBEAT_SECONDS = 15.0


def _load_run(session: Session, run_id: int) -> ProcessingRun | None:
    return session.scalar(
        select(ProcessingRun)
        .options(
            selectinload(ProcessingRun.findings),
            selectinload(ProcessingRun.audit_logs),
        )
        .where(ProcessingRun.id == run_id)
    )


@router.get("/runs/{run_id}")
def get_run(run_id: int, session: Session = Depends(get_db)) -> dict:
    """Return processing status, stage projections, findings, extracted data, and audit events."""
    run = _load_run(session, run_id)
    if run is None:
        raise NotFoundError("RUN_NOT_FOUND", f"Processing run {run_id} was not found.")
    return run_detail(run)


@router.get("/runs/{run_id}/events")
async def stream_run_events(
    run_id: int,
    request: Request,
    after_id: int | None = Query(default=None, ge=0),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    session: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream persisted audit events for a run over SSE, replaying after the supplied cursor."""
    run = session.get(ProcessingRun, run_id)
    if run is None:
        raise NotFoundError("RUN_NOT_FOUND", f"Processing run {run_id} was not found.")

    cursor = after_id or 0
    if last_event_id is not None and last_event_id.strip():
        try:
            header_cursor = int(last_event_id.strip())
        except ValueError as exc:
            raise BadRequestError(
                "INVALID_LAST_EVENT_ID",
                "The Last-Event-ID header must be a non-negative integer.",
            ) from exc
        if header_cursor < 0:
            raise BadRequestError(
                "INVALID_LAST_EVENT_ID",
                "The Last-Event-ID header must be a non-negative integer.",
            )
        cursor = header_cursor

    factory = session_factory_for(session)
    session.close()

    async def event_generator():
        current_cursor = cursor
        last_heartbeat = time.monotonic()
        while True:
            if await request.is_disconnected():
                return
            with factory() as poll_session:
                current_run = poll_session.get(ProcessingRun, run_id)
                if current_run is None:
                    return
                status_value = getattr(current_run.status, "value", current_run.status)
                logs = list(
                    poll_session.scalars(
                        select(AuditLog)
                        .where(
                            AuditLog.processing_run_id == run_id,
                            AuditLog.id > current_cursor,
                        )
                        .order_by(AuditLog.id)
                    )
                )

            terminal = False
            for log in logs:
                current_cursor = log.id
                payload = json.dumps(audit_event_dict(log), ensure_ascii=False)
                yield f"id: {log.id}\nevent: {log.event_type}\ndata: {payload}\n\n"
                if log.event_type in TERMINAL_EVENTS:
                    terminal = True
            if terminal or status_value in TERMINAL_RUN_STATUSES:
                return

            now = time.monotonic()
            if now - last_heartbeat >= SSE_HEARTBEAT_SECONDS:
                yield ": heartbeat\n\n"
                last_heartbeat = now
            await asyncio.sleep(SSE_POLL_SECONDS)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
