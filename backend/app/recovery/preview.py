from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from ..simulation.detection import observe
from ..simulation.engine import active_outages
from ..simulation.models import Base, EnvironmentState, Event, Record, ServiceOutage, Workflow
from .contracts import Action, ActionPreview, PreviewDependency, PreviewInvariant, PreviewRecord
from .policy import PolicyBlocked, classify
from .tools import EventInput, Scope, complete_repair


@dataclass(frozen=True)
class Snapshot:
    records: dict[str, PreviewRecord]
    events: list[dict]
    unavailable_services: list[str]

    def fingerprint(self) -> str:
        # Exclude generated timestamps and physical row IDs, which differ between preview and execution.
        content = {
            "records": {key: record.model_dump(mode="json") for key, record in self.records.items()},
            "events": self.events,
            "unavailable_services": self.unavailable_services,
        }
        return sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def capture(scope: Scope) -> Snapshot:
    rows = {
        record.step: record for record in scope.session.scalars(select(Record).where(
            Record.workflow_id == scope.workflow.id,
        ))
    }
    records = {
        step.id: PreviewRecord(
            step=step.id, service=step.service,
            status=rows[step.id].status if step.id in rows else "missing",
            data=rows[step.id].data if step.id in rows else None,
        )
        for step in scope.steps
    }
    messages: dict[str, int] = {}
    events = [
        {
            "step": event.step, "service": event.service, "outcome": event.outcome,
            "payload": event.payload, "message": messages.setdefault(event.message_id, len(messages)),
        }
        for event in scope.session.scalars(select(Event).where(
            Event.workflow_id == scope.workflow.id,
        ).order_by(Event.sequence))
    ]
    return Snapshot(records, events, sorted(active_outages(scope.session, scope.workflow.environment)))


def changed_steps(before: Snapshot, after: Snapshot) -> list[str]:
    return [
        step for step, record in before.records.items()
        if record != after.records[step]
        or [event for event in before.events if event["step"] == step]
        != [event for event in after.events if event["step"] == step]
    ]


def clone(row):
    return type(row)(**{column.key: getattr(row, column.key) for column in row.__table__.columns})


@contextmanager
def sandbox(scope: Scope) -> Iterator[Scope]:
    """Copy only simulated state needed by the canonical action handlers."""
    database = create_engine("sqlite://")
    try:
        Base.metadata.create_all(database, tables=[
            model.__table__ for model in (EnvironmentState, Workflow, Record, Event, ServiceOutage)
        ])
        with Session(database) as isolated:
            workflow = clone(scope.workflow)
            isolated.add(EnvironmentState(id=workflow.environment))
            isolated.add(workflow)
            for model in (Record, Event):
                isolated.add_all(
                    clone(row) for row in scope.session.scalars(
                        select(model).where(model.workflow_id == workflow.id)
                    )
                )
            isolated.add_all(
                clone(row) for row in scope.session.scalars(select(ServiceOutage).where(
                    ServiceOutage.environment == workflow.environment
                ))
            )
            isolated.flush()
            yield Scope(isolated, scope.run, workflow)
    finally:
        database.dispose()


def project(scope: Scope, action: Action, automatic_limit: int) -> ActionPreview:
    event, sensitive = classify(scope, action.tool, action.event_sequence)
    if event.step != action.step:
        raise PolicyBlocked("The preview source does not match the action step.")
    before = capture(scope)
    before_findings = observe(scope.session, scope.workflow)
    complete_repair(
        scope, EventInput(event_sequence=action.event_sequence),
        projection_only=action.tool == "synchronize_nonfinancial_record",
    )
    after = capture(scope)
    after_findings = observe(scope.session, scope.workflow)
    affected = changed_steps(before, after)
    records = [step for step in affected if before.records[step] != after.records[step]]
    if not records:
        raise PolicyBlocked("The isolated action projects no record changes.")
    dependencies = [
        PreviewDependency(
            from_step=upstream.id, to_step=downstream.id, proposed_update=downstream.id in affected,
        )
        for upstream, downstream in zip(scope.steps, scope.steps[1:])
        if upstream.id in affected or downstream.id in affected
    ]
    consequences = []
    if len(affected) > 1:
        consequences.append("The repair also advances downstream receipt or notification processing.")
    if any(key not in before_findings for key in after_findings):
        consequences.append("The simulated change introduces an additional invariant violation.")
    if after_findings:
        consequences.append("Some workflow violations are predicted to remain after this action.")
    if any(before.records[step].status == "failed" and after.records[step].status == "complete" for step in records):
        consequences.append("The retry appends a new delivery while retaining the failed delivery in history.")
    reasons = []
    if sensitive:
        reasons.append("sensitive_step")
    if len(records) > automatic_limit:
        reasons.append("blast_radius")
    return ActionPreview(
        baseline_fingerprint=before.fingerprint(),
        current_records=[before.records[step] for step in records],
        proposed_records=[after.records[step] for step in records],
        affected_steps=affected, dependencies=dependencies, affected_records=len(records),
        automatic_record_limit=automatic_limit, approval_reasons=reasons,
        invariants=[
            PreviewInvariant(
                step=step, check=check, expected=(after_findings.get(key) or before_findings[key]).expected,
                predicted="violated" if key in after_findings else "satisfied",
                observation=after_findings[key].observed if key in after_findings else None,
            )
            for key in sorted(before_findings.keys() | after_findings.keys()) for step, check in (key,)
        ],
        potential_consequences=consequences,
    )
