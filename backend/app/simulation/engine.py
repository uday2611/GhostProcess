from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid4, uuid5

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from .catalog import ENVIRONMENTS, Step
from .contracts import FailureRequest, Fault
from .detection import detect
from .models import (
    Challenge, ChallengeFault, EnvironmentState, EvaluationFault, Event, Incident, Record,
    ServiceOutage, Workflow,
)
from .rules import Invariant


class InvalidScenario(ValueError):
    pass


class ScenarioConflict(ValueError):
    pass


@dataclass(frozen=True)
class Scenario:
    fault: Fault
    target: Step
    outage_seconds: int | None


def plan_scenario(environment: str, request: FailureRequest) -> Scenario:
    steps = ENVIRONMENTS[environment].steps
    default = steps[-1] if request.fault == "failed_notification" else steps[2]
    target = default
    if request.step is not None:
        target = next((step for step in steps if step.id == request.step), None)
    if target is None:
        raise InvalidScenario("Unknown target step for this environment.")
    if request.fault == "failed_notification" and target != steps[-1]:
        raise InvalidScenario("Notification failures require the notification step.")
    if request.fault in ("out_of_order", "missing_record") and target == steps[0]:
        raise InvalidScenario("This scenario requires a step with a predecessor.")
    if request.outage_seconds is not None and request.fault != "service_outage":
        raise InvalidScenario("Outage duration applies only to service outages.")
    duration = (request.outage_seconds or 60) if request.fault == "service_outage" else None
    return Scenario(request.fault, target, duration)


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def active_outages(session: Session, environment: str) -> dict[str, str]:
    return {
        outage.service: outage.unavailable_until
        for outage in session.scalars(select(ServiceOutage).where(
            ServiceOutage.environment == environment, ServiceOutage.unavailable_until > now()
        ))
    }


def lock_environment(session: Session, environment: str) -> None:
    session.execute(
        update(EnvironmentState).where(EnvironmentState.id == environment)
        .values(revision=EnvironmentState.revision + 1)
    )


def deliver(
    session: Session,
    workflow: Workflow,
    step: Step,
    ready: bool,
    fault: Fault | None,
    outages: dict[str, str],
    source_event: Event | None = None,
) -> bool:
    if fault == "dropped_webhook":
        return False

    timestamp = now()
    payload = {"workflow_id": workflow.id, "step": step.id, "reference": workflow.subject["reference"]}
    if source_event is not None:
        payload = {**source_event.payload, "replayed_from": source_event.sequence}
    if fault == "malformed_payload":
        del payload["reference"]

    outcome = "accepted"
    status = "complete"
    if outages.get(step.service, "") > timestamp:
        outcome = "unavailable"
    elif not ready or "reference" not in payload:
        outcome = "rejected"
    elif fault == "failed_notification":
        outcome, status = "failed", "failed"
    elif fault == "stale_state":
        status = "pending"

    message_id = str(uuid4())
    session.add(Event(
        message_id=message_id, workflow_id=workflow.id, step=step.id, service=step.service,
        outcome=outcome, payload=payload, occurred_at=timestamp,
    ))
    if outcome == "accepted" and fault == "duplicate_event":
        session.add(Event(
            message_id=message_id, workflow_id=workflow.id, step=step.id, service=step.service,
            outcome="ignored", payload=payload, occurred_at=timestamp,
        ))
    if outcome in ("accepted", "failed") and fault != "missing_record":
        save_projection(session, workflow, step, status, timestamp)
        return status == "complete"
    return False


def save_projection(session: Session, workflow: Workflow, step: Step, status: str, timestamp: str) -> None:
    data = {**workflow.subject, "record_id": f"{workflow.subject['reference']}/{step.id}"}
    session.merge(Record(
        workflow_id=workflow.id, step=step.id, service=step.service, status=status,
        data=data, updated_at=timestamp,
    ))


def replay(session: Session, workflow: Workflow, scenarios: tuple[Scenario, ...] = ()) -> None:
    steps = list(ENVIRONMENTS[workflow.environment].steps)
    completed = set()
    predecessor = dict(zip(steps[1:], steps))
    outages = active_outages(session, workflow.environment)
    targeted = {scenario.target: scenario for scenario in scenarios}
    for scenario in scenarios:
        if scenario.fault == "out_of_order":
            index = steps.index(scenario.target)
            steps[index - 1], steps[index] = steps[index], steps[index - 1]

    for step in steps:
        scenario = targeted.get(step)
        fault = scenario.fault if scenario else None
        ready = step not in predecessor or predecessor[step] in completed
        if not ready and fault != "out_of_order":
            continue
        if scenario and fault == "service_outage" and scenario.outage_seconds is not None:
            until = datetime.now(UTC) + timedelta(seconds=scenario.outage_seconds)
            outages[step.service] = until.isoformat(timespec="microseconds")
            session.merge(ServiceOutage(
                environment=workflow.environment, service=step.service,
                unavailable_until=outages[step.service],
            ))
        if deliver(session, workflow, step, ready, fault, outages):
            completed.add(step)


def clear_workflows(session: Session, workflow_ids: list[str]) -> None:
    for model in (Incident, Event, Record, EvaluationFault):
        session.execute(delete(model).where(model.workflow_id.in_(workflow_ids)))


def inject(
    session: Session, workflow: Workflow, scenario: Scenario, invariants: list[Invariant]
) -> None:
    existing = session.scalar(
        select(EvaluationFault.workflow_id).where(EvaluationFault.workflow_id == workflow.id)
    )
    challenged = session.scalar(select(ChallengeFault.workflow_id).where(
        ChallengeFault.workflow_id == workflow.id
    ).limit(1))
    if existing is not None or challenged is not None:
        raise ScenarioConflict("Reset this workflow before injecting another failure.")
    if active_outages(session, workflow.environment):
        raise ScenarioConflict("Wait for the active service outage to end or reset the environment.")
    clear_workflows(session, [workflow.id])
    replay(session, workflow, (scenario,))
    detect(session, workflow, invariants)
    session.add(EvaluationFault(
        workflow_id=workflow.id, fault=scenario.fault, step=scenario.target.id,
        outage_seconds=scenario.outage_seconds, injected_at=now(),
    ))


def reset_workflow(session: Session, workflow: Workflow, invariants: list[Invariant]) -> None:
    """Restore one workflow under the environment lock. Keep other challenge members intact."""
    faults = list(session.scalars(select(ChallengeFault).where(ChallengeFault.workflow_id == workflow.id)))
    individual = session.get(EvaluationFault, workflow.id)
    assignments = [*faults, *([individual] if individual else [])]
    steps = ENVIRONMENTS[workflow.environment].steps
    owned_services = {step.service for step in steps for fault in assignments
                      if fault.fault == "service_outage" and fault.step == step.id}
    if active_outages(session, workflow.environment).keys() - owned_services:
        raise ScenarioConflict("A different workflow has an active service outage. Wait for it to end before resetting.")
    if owned_services:
        session.execute(delete(ServiceOutage).where(
            ServiceOutage.environment == workflow.environment, ServiceOutage.service.in_(owned_services),
        ))

    for challenge_id in {fault.challenge_id for fault in faults}:
        challenge = session.get(Challenge, challenge_id)
        session.execute(delete(ChallengeFault).where(
            ChallengeFault.challenge_id == challenge_id, ChallengeFault.workflow_id == workflow.id,
        ))
        challenge.workflow_ids = [item for item in challenge.workflow_ids if item != workflow.id]
        if not challenge.workflow_ids:
            session.delete(challenge)
    clear_workflows(session, [workflow.id])
    replay(session, workflow)
    detect(session, workflow, invariants)


def reset(session: Session, environment: str, invariants: list[Invariant]) -> int:
    workflows = list(session.scalars(select(Workflow).where(Workflow.environment == environment)))
    session.execute(delete(ChallengeFault).where(ChallengeFault.challenge_id.in_(
        select(Challenge.id).where(Challenge.environment == environment)
    )))
    session.execute(delete(Challenge).where(Challenge.environment == environment))
    clear_workflows(session, [workflow.id for workflow in workflows])
    session.execute(delete(ServiceOutage).where(ServiceOutage.environment == environment))
    for workflow in workflows:
        replay(session, workflow)
        detect(session, workflow, invariants)
    return len(workflows)


def seed(session: Session) -> None:
    for environment_id, environment in ENVIRONMENTS.items():
        if session.get(EnvironmentState, environment_id):
            continue
        session.add(EnvironmentState(id=environment_id))
        session.flush()
        for subject in environment.subjects:
            workflow_id = uuid5(NAMESPACE_URL, f"ghostprocess-demo/{environment_id}/{subject['reference']}")
            workflow = Workflow(id=str(workflow_id), environment=environment_id, subject=subject)
            session.add(workflow)
            session.flush()
            replay(session, workflow)
