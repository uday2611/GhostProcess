import json
from time import monotonic, sleep
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, StreamingResponse

from ..llm import provider_issue
from ..simulation.api import require_operator
from . import console, memory, report
from .contracts import (
    Analytics, ApprovalRequest, AuditTool, MemoryCase, ProviderStatus, RunSummary, RunView,
    StartRun, TimelineEvent,
)
from .models import RecoveryRun
from .service import Conflict, MissingRun, RecoveryService

router = APIRouter(
    prefix="/api/v1/recovery/runs", tags=["recovery"], dependencies=[Depends(require_operator)],
)


def service(request: Request) -> RecoveryService:
    demo = getattr(request.state, "demo", None)
    if demo is not None:
        return demo.recovery
    return request.app.state.recovery


Service = Annotated[RecoveryService, Depends(service)]


def require_reasoner(recovery: RecoveryService) -> None:
    if recovery.reasoner is None:
        messages = {
            "missing_api_key": "The backend LLM API key is missing.",
            "missing_model": "The backend LLM model is missing.",
            "disabled": "The backend LLM provider is disabled.",
        }
        raise HTTPException(
            status_code=503, detail=messages.get(provider_issue(recovery.settings), "The LLM provider is unavailable."),
        )


def call(handler, *args):
    try:
        return handler(*args)
    except MissingRun as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except Conflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("", status_code=202)
def start(body: StartRun, recovery: Service) -> RunView:
    require_reasoner(recovery)
    return call(recovery.start, str(body.incident_id))


@router.get("")
def runs(recovery: Service, limit: Annotated[int, Query(ge=1, le=500)] = 100) -> list[RunSummary]:
    with recovery.sessions() as session:
        return console.runs(session, limit)


@router.get("/audit")
def audit(recovery: Service, limit: Annotated[int, Query(ge=1, le=500)] = 100) -> list[AuditTool]:
    with recovery.sessions() as session:
        return console.tool_audit(session, limit)


@router.get("/analytics")
def analytics(recovery: Service) -> Analytics:
    with recovery.sessions() as session:
        return console.analytics(session)


@router.get("/provider")
def provider(recovery: Service) -> ProviderStatus:
    return ProviderStatus(
        configured=recovery.reasoner is not None,
        issue=provider_issue(recovery.settings) if recovery.reasoner is None else None,
    )


@router.get("/memory")
def memory_cases(recovery: Service) -> list[MemoryCase]:
    with recovery.sessions() as session:
        return memory.verified_cases(session)


@router.get("/{run_id}")
def detail(run_id: UUID, recovery: Service) -> RunView:
    return call(recovery.get, str(run_id))


@router.post("/{run_id}/approval", status_code=202)
def approve(run_id: UUID, decision: ApprovalRequest, recovery: Service) -> RunView:
    if decision.approved:
        require_reasoner(recovery)
    return call(recovery.decide, str(run_id), decision)


@router.post("/{run_id}/cancel", status_code=202)
def cancel(run_id: UUID, recovery: Service) -> RunView:
    return call(recovery.cancel, str(run_id))


@router.get("/{run_id}/timeline")
def timeline(
    run_id: UUID, recovery: Service, after: Annotated[int, Query(ge=0)] = 0,
) -> list[TimelineEvent]:
    call(recovery.get, str(run_id))
    events, _ = recovery.activity(str(run_id), after)
    return [TimelineEvent.model_validate(event) for event in events]


@router.get("/{run_id}/report", response_class=PlainTextResponse)
def case_report(run_id: UUID, recovery: Service) -> PlainTextResponse:
    with recovery.sessions() as session:
        run = session.get(RecoveryRun, str(run_id))
        if run is None:
            raise HTTPException(status_code=404, detail="Recovery run not found.")
        return PlainTextResponse(
            report.render(session, run),
            headers={"Content-Disposition": f'attachment; filename="ghostprocess-case-{run_id}.txt"',
                     "Cache-Control": "no-store"},
        )


@router.get("/{run_id}/activity")
def activity(
    run_id: UUID, recovery: Service, request: Request,
    last_event_id: Annotated[int, Header(alias="Last-Event-ID", ge=0)] = 0,
) -> StreamingResponse:
    call(recovery.get, str(run_id))
    demo = getattr(request.state, "demo", None)

    def stream():
        cursor = last_event_id
        while True:
            if demo is not None and monotonic() >= demo.deadline:
                yield 'event: status\ndata: {"status":"session_expired"}\n\n'
                break
            events, status = recovery.activity(str(run_id), cursor)
            for event in events:
                cursor = event["id"]
                yield f"id: {cursor}\nevent: activity\ndata: {json.dumps(event)}\n\n"
            if len(events) == 100:
                continue
            if status in ("awaiting_approval", "recovered", "escalated", "cancelled"):
                yield f"event: status\ndata: {json.dumps({'status': status})}\n\n"
                break
            yield ": keep-alive\n\n"
            sleep(0.3)

    return StreamingResponse(
        stream(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
