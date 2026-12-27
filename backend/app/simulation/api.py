from collections import defaultdict
from collections.abc import Iterator
from hmac import compare_digest
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..recovery.models import ACTIVE, RecoveryRun
from . import challenges, engine
from .catalog import ENVIRONMENTS
from .contracts import (
    ChallengeRequest, ChallengeView, EnvironmentView, EventView, FailureRequest, FailureResponse, IncidentView,
    CloseIncidentRequest, OperatorActionView, RecordView, ResetResponse, ServiceView, StepView,
    WorkflowResetRequest, WorkflowView,
)
from .models import Challenge, Event, Incident, OperatorAction, Record, Workflow

router = APIRouter(prefix="/api/v1/environments", tags=["simulation"])
bearer = HTTPBearer(auto_error=False)


def session_for(request: Request) -> Iterator[Session]:
    demo = getattr(request.state, "demo", None)
    sessions = demo.sessions if demo is not None else request.app.state.simulation_sessions
    with sessions() as session:
        yield session


def require_environment(environment: str) -> str:
    if environment not in ENVIRONMENTS:
        raise HTTPException(status_code=404, detail="Environment not found.")
    return environment


def require_operator(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    if getattr(request.state, "demo", None) is not None:
        return
    secret = request.app.state.settings.simulation_token
    if secret is None or not secret.get_secret_value().strip():
        raise HTTPException(status_code=503, detail="Simulation controls are disabled.")
    if credentials is None or not compare_digest(
        credentials.credentials.encode(), secret.get_secret_value().encode()
    ):
        raise HTTPException(
            status_code=401, detail="Simulation operator authorization required.",
            headers={"WWW-Authenticate": "Bearer"},
        )


Database = Annotated[Session, Depends(session_for)]
Environment = Annotated[str, Depends(require_environment)]


def find_workflow(session: Session, environment: str, workflow_id: UUID) -> Workflow:
    workflow = session.get(Workflow, str(workflow_id))
    if workflow is None or workflow.environment != environment:
        raise HTTPException(status_code=404, detail="Workflow not found.")
    return workflow


def workflow_views(session: Session, workflows: list[Workflow]) -> list[WorkflowView]:
    if not workflows:
        return []
    record_maps: dict[str, dict[str, Record]] = defaultdict(dict)
    for record in session.scalars(
        select(Record).where(Record.workflow_id.in_([workflow.id for workflow in workflows]))
    ):
        record_maps[record.workflow_id][record.step] = record

    views = []
    for workflow in workflows:
        records = record_maps[workflow.id]
        steps = ENVIRONMENTS[workflow.environment].steps
        current = None
        for step in steps:
            if step.id not in records or records[step.id].status != "complete":
                break
            current = step.id
        views.append(WorkflowView(
            id=workflow.id, environment=workflow.environment, subject=workflow.subject,
            status="complete" if current == steps[-1].id else "stalled", current_step=current,
            records=[RecordView.model_validate(records[step.id]) for step in steps if step.id in records],
        ))
    return views


@router.get("")
def environments() -> list[EnvironmentView]:
    return [
        EnvironmentView(id=key, name=environment.name, steps=[
            StepView.model_validate(step) for step in environment.steps
        ])
        for key, environment in ENVIRONMENTS.items()
    ]


@router.get("/{environment}/workflows")
def workflows(environment: Environment, session: Database) -> list[WorkflowView]:
    rows = list(session.scalars(
        select(Workflow).where(Workflow.environment == environment).order_by(Workflow.id)
    ))
    return workflow_views(session, rows)


@router.get("/{environment}/workflows/{workflow_id}")
def workflow(environment: Environment, workflow_id: UUID, session: Database) -> WorkflowView:
    return workflow_views(session, [find_workflow(session, environment, workflow_id)])[0]


@router.get("/{environment}/events")
def events(
    environment: Environment, session: Database, workflow_id: UUID | None = None,
    after: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[EventView]:
    query = select(Event).join(Workflow).where(
        Workflow.environment == environment, Event.sequence > after
    )
    if workflow_id is not None:
        find_workflow(session, environment, workflow_id)
        query = query.where(Event.workflow_id == str(workflow_id))
    return [
        EventView.model_validate(event)
        for event in session.scalars(query.order_by(Event.sequence).limit(limit))
    ]


@router.get("/{environment}/services/health")
def services(environment: Environment, session: Database) -> list[ServiceView]:
    outages = engine.active_outages(session, environment)
    names = dict.fromkeys(step.service for step in ENVIRONMENTS[environment].steps)
    return [
        ServiceView(
            service=name, status="unavailable" if name in outages else "healthy",
            unavailable_until=outages.get(name),
        )
        for name in names
    ]


@router.get("/{environment}/incidents")
def incidents(
    environment: Environment, session: Database, workflow_id: UUID | None = None,
    status: Literal["open", "all"] = "open",
) -> list[IncidentView]:
    query = select(Incident).join(Workflow).where(Workflow.environment == environment)
    if status == "open":
        query = query.where(Incident.status == "open")
    if workflow_id is not None:
        find_workflow(session, environment, workflow_id)
        query = query.where(Incident.workflow_id == str(workflow_id))
    return [
        IncidentView.model_validate(incident)
        for incident in session.scalars(query.order_by(Incident.created_at, Incident.id))
    ]


@router.post(
    "/{environment}/failures", include_in_schema=False, dependencies=[Depends(require_operator)],
)
def inject_failure(
    environment: Environment, body: FailureRequest, request: Request, session: Database,
) -> FailureResponse:
    invariants = request.app.state.settings.simulation_invariants
    try:
        scenario = engine.plan_scenario(environment, body)
        with session.begin():
            engine.lock_environment(session, environment)
            target = find_workflow(session, environment, body.workflow_id)
            engine.inject(session, target, scenario, invariants)
    except engine.InvalidScenario as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except engine.ScenarioConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return FailureResponse(workflow_id=body.workflow_id)


def ensure_idle(session: Session, workflow_id: str) -> None:
    # RecoveryService.start takes the same environment lock before queuing work.
    active = session.scalar(select(RecoveryRun.id).where(
        RecoveryRun.workflow_id == workflow_id, RecoveryRun.status.in_(ACTIVE),
    ).limit(1))
    if active:
        raise HTTPException(status_code=409, detail="Finish or cancel the active investigation first.")


@router.get("/operator-actions", dependencies=[Depends(require_operator)])
def operator_actions(
    session: Database, limit: Annotated[int, Query(ge=1, le=500)] = 250,
) -> list[OperatorActionView]:
    rows = session.scalars(select(OperatorAction).order_by(OperatorAction.id.desc()).limit(limit))
    return [OperatorActionView.model_validate(row) for row in rows]


@router.post("/{environment}/incidents/{incident_id}/close", dependencies=[Depends(require_operator)])
def close_incident(
    environment: Environment, incident_id: UUID, body: CloseIncidentRequest, session: Database,
) -> OperatorActionView:
    with session.begin():
        engine.lock_environment(session, environment)
        incident = session.scalar(select(Incident).join(Workflow).where(
            Incident.id == str(incident_id), Workflow.environment == environment,
        ))
        if incident is None:
            raise HTTPException(status_code=404, detail="Incident not found.")
        if incident.status != "open":
            raise HTTPException(status_code=409, detail="This incident is no longer open.")
        ensure_idle(session, incident.workflow_id)
        incident.status = "closed"
        entry = OperatorAction(
            action="incident_closed", environment=environment, workflow_id=incident.workflow_id,
            incident_id=incident.id, step=incident.step, rule_id=incident.rule_id,
            reason=body.reason, created_at=engine.now(),
        )
        session.add(entry)
        session.flush()
        return OperatorActionView.model_validate(entry)


@router.post("/{environment}/workflows/{workflow_id}/reset", dependencies=[Depends(require_operator)])
def reset_workflow(
    environment: Environment, workflow_id: UUID, request: Request, session: Database,
    body: WorkflowResetRequest | None = None,
) -> OperatorActionView:
    with session.begin():
        engine.lock_environment(session, environment)
        target = find_workflow(session, environment, workflow_id)
        ensure_idle(session, target.id)
        if body and body.incident_id and not session.scalar(select(Incident.id).where(
            Incident.workflow_id == target.id, Incident.id == str(body.incident_id),
        )):
            raise HTTPException(status_code=409, detail="This incident is no longer on the workflow. Refresh before resetting.")
        try:
            engine.reset_workflow(session, target, request.app.state.settings.simulation_invariants)
        except engine.ScenarioConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        entry = OperatorAction(
            action="workflow_reset", environment=environment, workflow_id=target.id,
            reason="Restored sample records and cleared the workflow’s simulated incidents and events.",
            created_at=engine.now(),
        )
        session.add(entry)
        session.flush()
        return OperatorActionView.model_validate(entry)


@router.post("/{environment}/reset", dependencies=[Depends(require_operator)])
def reset_environment(environment: Environment, request: Request, session: Database) -> ResetResponse:
    with session.begin():
        engine.lock_environment(session, environment)
        count = engine.reset(session, environment, request.app.state.settings.simulation_invariants)
    return ResetResponse(environment=environment, workflow_count=count)


@router.post(
    "/{environment}/challenges", status_code=201, dependencies=[Depends(require_operator)],
)
def generate_challenge(
    environment: Environment, body: ChallengeRequest, request: Request, session: Database,
) -> ChallengeView:
    try:
        with session.begin():
            engine.lock_environment(session, environment)
            challenge = challenges.generate(
                session, environment, body.seed, request.app.state.settings.simulation_invariants,
            )
            return ChallengeView.model_validate(challenge)
    except engine.ScenarioConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/{environment}/challenges/{challenge_id}", dependencies=[Depends(require_operator)])
def challenge(environment: Environment, challenge_id: UUID, session: Database) -> ChallengeView:
    row = session.get(Challenge, str(challenge_id))
    if row is None or row.environment != environment:
        raise HTTPException(status_code=404, detail="Challenge not found.")
    return ChallengeView.model_validate(row)
