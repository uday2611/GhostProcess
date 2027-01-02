from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal
from uuid import uuid4

from pydantic import Field, StrictBool, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..simulation.catalog import ENVIRONMENTS, Step
from ..simulation.detection import observe
from ..simulation.engine import active_outages, deliver, now, save_projection
from ..simulation.models import Event, Incident, Record, Workflow
from .contracts import Identifier, MemoryCase, Schema
from .memory import similar_cases
from .models import EscalationTicket, RecoveryRun


class NoArgs(Schema):
    pass


class EventQuery(Schema):
    step: Identifier | None = None
    limit: int = Field(default=12, ge=1, le=25, strict=True)


class Projection(Schema):
    step: str
    service: str
    status: str
    reference_matches: bool


class WorkflowResult(Schema):
    reference: str
    expected_steps: list[str]
    records: list[Projection]


class BusinessDetails(Schema):
    reference: str
    facts: dict[str, str | int]
    records: list[Projection]


class EventFact(Schema):
    sequence: int = Field(gt=0, strict=True)
    step: str
    service: str
    outcome: Literal["accepted", "ignored", "unavailable", "rejected", "failed"]
    identifiers_match: StrictBool


class EventResults(Schema):
    events: list[EventFact]


class HealthResult(Schema):
    statuses: dict[str, Literal["healthy", "unavailable"]]


class Finding(Schema):
    step: str
    check: str
    expected: str
    observed: str
    event_sequences: list[int]


class Comparison(Schema):
    findings: list[Finding]


class MemoryResult(Schema):
    recoveries: list[MemoryCase]


class EventInput(Schema):
    event_sequence: int = Field(gt=0, strict=True)


class ChangeResult(Schema):
    updated_steps: list[str]


class EscalationInput(Schema):
    reason: Literal[
        "budget_exhausted", "timeout", "insufficient_evidence", "policy_blocked",
        "approval_denied", "verification_failed", "provider_error", "provider_rate_limited",
        "provider_unavailable", "internal_error", "interrupted", "invalid_model_output",
    ]


class EscalationResult(Schema):
    ticket_id: str


@dataclass(frozen=True)
class Scope:
    session: Session
    run: RecoveryRun
    workflow: Workflow

    @property
    def steps(self) -> tuple[Step, ...]:
        return ENVIRONMENTS[self.workflow.environment].steps


@dataclass(frozen=True)
class Tool:
    input: type[Schema]
    output: type[Schema]
    handler: Callable
    description: str
    effect: Literal["read", "write", "internal"]
    environment: str | None = None


class ToolOutputError(ValueError):
    pass


@dataclass
class Registry:
    tools: dict[str, Tool] = field(default_factory=dict)

    def register(self, name: str, tool: Tool) -> None:
        if name in self.tools:
            raise ValueError(f"Duplicate tool registration: {name}")
        self.tools[name] = tool

    def available(self, environment: str, effect: str) -> dict[str, dict]:
        return {
            name: {"description": tool.description, "input": tool.input.model_json_schema()}
            for name, tool in self.tools.items()
            if tool.effect == effect and tool.environment in (None, environment)
        }

    def dispatch(self, scope: Scope, name: str, arguments: dict, effect: str) -> Schema:
        tool = self.tools.get(name)
        if tool is None or tool.effect != effect or tool.environment not in (
            None, scope.workflow.environment,
        ):
            raise ValueError("Tool unavailable in this scope.")
        validated = tool.input.model_validate(arguments)
        try:
            return tool.output.model_validate(tool.handler(scope, validated))
        except ValidationError as error:
            raise ToolOutputError("The tool returned data outside its output schema.") from error


def projections(scope: Scope) -> list[Projection]:
    records = scope.session.scalars(
        select(Record).where(Record.workflow_id == scope.workflow.id).order_by(Record.step)
    )
    return [
        Projection(
            step=record.step, service=record.service, status=record.status,
            reference_matches=record.data.get("reference") == scope.workflow.subject["reference"],
        )
        for record in records
    ]


def workflow_state(scope: Scope, _: NoArgs) -> WorkflowResult:
    return WorkflowResult(
        reference=scope.workflow.subject["reference"], expected_steps=[step.id for step in scope.steps],
        records=projections(scope),
    )


def details(scope: Scope, _: NoArgs) -> BusinessDetails:
    visible = {"amount_minor", "currency", "item", "program", "role", "assessment"}
    return BusinessDetails(
        reference=scope.workflow.subject["reference"],
        facts={key: value for key, value in scope.workflow.subject.items() if key in visible},
        records=projections(scope),
    )


def identifiers_match(event: Event, workflow: Workflow) -> bool:
    return (
        event.payload.get("workflow_id") == workflow.id and event.payload.get("step") == event.step
        and event.payload.get("reference") == workflow.subject["reference"]
    )


def event_results(scope: Scope, query: EventQuery, failures_only: bool = False) -> EventResults:
    events = select(Event).where(Event.workflow_id == scope.workflow.id)
    if query.step is not None:
        events = events.where(Event.step == query.step)
    if failures_only:
        events = events.where(Event.outcome.in_(("failed", "rejected", "unavailable")))
    rows = list(scope.session.scalars(events.order_by(Event.sequence.desc()).limit(query.limit)))
    return EventResults(events=[
        EventFact(
            sequence=event.sequence, step=event.step, service=event.service,
            outcome=event.outcome, identifiers_match=identifiers_match(event, scope.workflow),
        )
        for event in reversed(rows)
    ])


def service_health(scope: Scope, _: NoArgs) -> HealthResult:
    unavailable = active_outages(scope.session, scope.workflow.environment)
    return HealthResult(statuses={
        step.service: "unavailable" if step.service in unavailable else "healthy"
        for step in scope.steps
    })


def compare_records(scope: Scope, _: NoArgs) -> Comparison:
    return Comparison(findings=[
        Finding(
            step=step, check=check, expected=problem.expected, observed=problem.observed,
            event_sequences=problem.sequences,
        )
        for (step, check), problem in observe(scope.session, scope.workflow).items()
    ])


def search_memory(scope: Scope, _: NoArgs) -> MemoryResult:
    incident = scope.session.scalar(select(Incident).where(Incident.id == scope.run.incident_id))
    if incident is None:
        return MemoryResult(recoveries=[])
    events = scope.session.scalars(select(Event).where(
        Event.workflow_id == scope.workflow.id, Event.step == incident.step,
    ))
    patterns = {f"{event.step}:{event.outcome}" for event in events}
    return MemoryResult(recoveries=similar_cases(
        scope.session, scope.workflow.environment, incident.step, incident.rule_id, patterns,
    ))


def complete_repair(scope: Scope, args: EventInput, projection_only: bool = False) -> ChangeResult:
    event = scope.session.get(Event, args.event_sequence)
    step = next(step for step in scope.steps if step.id == event.step)
    if projection_only:
        save_projection(scope.session, scope.workflow, step, "complete", now())
    else:
        if not deliver(scope.session, scope.workflow, step, True, None, {}, source_event=event):
            return ChangeResult(updated_steps=[])

    updated = [step.id]
    # Normal downstream continuation for unattempted, local receipt and notification projections.
    for following in scope.steps[scope.steps.index(step) + 1:]:
        if not (following.id == "receipt_generated" or following.service == "notification_service"):
            break
        if scope.session.get(Record, (scope.workflow.id, following.id)) is not None:
            break
        if scope.session.scalar(select(Event.sequence).where(
            Event.workflow_id == scope.workflow.id, Event.step == following.id,
        ).limit(1)) is not None:
            break
        if following.service in active_outages(scope.session, scope.workflow.environment):
            break
        if not deliver(scope.session, scope.workflow, following, True, None, {}):
            break
        updated.append(following.id)
    return ChangeResult(updated_steps=updated)


def create_ticket(scope: Scope, request: EscalationInput) -> EscalationResult:
    ticket_id = scope.session.scalar(
        select(EscalationTicket.id).where(EscalationTicket.run_id == scope.run.id)
    )
    if ticket_id is None:
        ticket_id = str(uuid4())
        scope.session.add(EscalationTicket(
            id=ticket_id, run_id=scope.run.id, reason=request.reason, created_at=now(),
        ))
    return EscalationResult(ticket_id=ticket_id)


def build_registry() -> Registry:
    registry = Registry()
    for name, tool in (
        ("get_workflow_state", Tool(NoArgs, WorkflowResult, workflow_state, "Read workflow projections.", "read")),
        ("get_transaction_details", Tool(NoArgs, BusinessDetails, details, "Read tuition and payment projections.", "read", "education")),
        ("get_order_details", Tool(NoArgs, BusinessDetails, details, "Read order and refund projections.", "read", "e-commerce")),
        ("get_assessment_details", Tool(NoArgs, BusinessDetails, details, "Read assessment and ATS projections.", "read", "recruitment")),
        ("query_event_history", Tool(EventQuery, EventResults, event_results, "Read ordered delivery evidence, optionally for one step.", "read")),
        ("check_service_health", Tool(NoArgs, HealthResult, service_health, "Read current service availability.", "read")),
        ("compare_system_records", Tool(NoArgs, Comparison, compare_records, "Compare projections against workflow invariants.", "read")),
        ("inspect_failed_events", Tool(EventQuery, EventResults, lambda scope, query: event_results(scope, query, True), "Read rejected, failed or unavailable deliveries.", "read")),
        ("search_recovery_memory", Tool(NoArgs, MemoryResult, search_memory, "Find similar verified historical cases. Treat them as supporting context and verify the current case independently.", "read")),
        ("replay_verified_event", Tool(EventInput, ChangeResult, complete_repair, "Replay an evidenced valid rejected or unavailable delivery for an allowed nonfinancial step.", "write")),
        ("synchronize_nonfinancial_record", Tool(EventInput, ChangeResult, lambda scope, args: complete_repair(scope, args, True), "Rebuild an allowed projection from its accepted event.", "write")),
        ("retry_failed_notification", Tool(EventInput, ChangeResult, complete_repair, "Retry a failed local notification using its validated event.", "write")),
        ("create_escalation_ticket", Tool(EscalationInput, EscalationResult, create_ticket, "Open one local escalation ticket for the run.", "internal")),
    ):
        registry.register(name, tool)
    return registry
