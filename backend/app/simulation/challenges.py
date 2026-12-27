from random import Random
from secrets import randbits
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from .catalog import ENVIRONMENTS
from .contracts import Fault
from .detection import detect
from .engine import Scenario, ScenarioConflict, active_outages, clear_workflows, now, replay
from .models import Challenge, ChallengeFault, EvaluationFault, Incident, Workflow
from .rules import Invariant

COMPOUND_FAULTS: tuple[Fault, ...] = (
    "dropped_webhook", "stale_state", "missing_record", "out_of_order",
    "malformed_payload", "failed_notification",
)
TERMINAL_FAULTS: tuple[Fault, ...] = (
    "failed_notification", "missing_record", "stale_state", "out_of_order", "service_outage",
)


def generate(
    session: Session, environment: str, seed: int | None, invariants: list[Invariant],
) -> Challenge:
    workflows = list(session.scalars(
        select(Workflow).where(Workflow.environment == environment).order_by(Workflow.id)
    ))
    ids = [workflow.id for workflow in workflows]
    previous_challenge = session.scalar(
        select(Challenge.id).where(Challenge.environment == environment).limit(1)
    )
    previous_injection = session.scalar(
        select(EvaluationFault.workflow_id).where(EvaluationFault.workflow_id.in_(ids)).limit(1)
    )
    open_incident = session.scalar(
        select(Incident.id).where(Incident.workflow_id.in_(ids), Incident.status == "open").limit(1)
    )
    if len(ids) < 2 or previous_challenge or previous_injection or open_incident or active_outages(session, environment):
        raise ScenarioConflict("Reset this environment before generating a new challenge.")

    seed = randbits(31) if seed is None else seed
    rng = Random(seed)
    compound_workflow, terminal_workflow = rng.sample(workflows, 2)
    steps = ENVIRONMENTS[environment].steps
    compound_fault = rng.choice(COMPOUND_FAULTS)
    target_index = len(steps) - 1 if compound_fault == "failed_notification" else rng.randrange(2, len(steps))
    duplicate_index = rng.randrange(target_index)
    terminal_fault = rng.choice(TERMINAL_FAULTS)
    assignments = (
        (compound_workflow, (
            Scenario("duplicate_event", steps[duplicate_index], None),
            Scenario(compound_fault, steps[target_index], None),
        )),
        (terminal_workflow, (
            Scenario(terminal_fault, steps[-1], rng.randint(8, 15) if terminal_fault == "service_outage" else None),
        )),
    )
    challenge = Challenge(
        id=str(uuid4()), environment=environment, seed=seed, created_at=now(),
        workflow_ids=[workflow.id for workflow, _ in assignments],
    )
    session.add(challenge)
    session.flush()
    clear_workflows(session, challenge.workflow_ids)
    for workflow, scenarios in assignments:
        replay(session, workflow, scenarios)
        detect(session, workflow, invariants)
        session.add_all([
            ChallengeFault(
                challenge_id=challenge.id, workflow_id=workflow.id, step=scenario.target.id,
                fault=scenario.fault, outage_seconds=scenario.outage_seconds,
            )
            for scenario in scenarios
        ])
    return challenge
