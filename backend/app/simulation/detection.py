from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from .catalog import ENVIRONMENTS
from .models import Event, Incident, Record, Workflow
from .rules import Check, Invariant


@dataclass(frozen=True)
class Violation:
    expected: str
    observed: str
    sequences: list[int]


def observe(session: Session, workflow: Workflow) -> dict[tuple[str, Check], Violation]:
    steps = ENVIRONMENTS[workflow.environment].steps
    records = {
        record.step: record for record in session.scalars(
            select(Record).where(Record.workflow_id == workflow.id)
        )
    }
    events = list(session.scalars(
        select(Event).where(Event.workflow_id == workflow.id).order_by(Event.sequence)
    ))
    accepted = {event.step: event.sequence for event in events if event.outcome == "accepted"}
    message_counts = Counter(event.message_id for event in events)
    violations: dict[tuple[str, Check], Violation] = {}

    for index, step in enumerate(steps):
        key = step.id
        prior_step = steps[index - 1].id if index else None
        prior_record = records.get(prior_step) if prior_step else None
        record = records.get(key)
        deliveries = [event for event in events if event.step == key]
        sequences = [event.sequence for event in deliveries]
        observed_status = f"Record status is {record.status}." if record else "No record found."
        wrong_reference = record is not None and (
            record.data.get("reference") != workflow.subject["reference"]
        )

        if not prior_step or (prior_record and prior_record.status == "complete"):
            if record is None or record.status != "complete":
                violations[key, "progress"] = Violation(
                    "A completed record after its prerequisite.", observed_status, sequences
                )
        if key in accepted and (record is None or record.status != "complete" or wrong_reference):
            violations[key, "projection"] = Violation(
                "An accepted delivery has a completed record with the same reference.",
                "Record reference does not match." if wrong_reference else observed_status,
                [accepted[key]],
            )

        duplicates = [event.sequence for event in deliveries if message_counts[event.message_id] > 1]
        if duplicates:
            violations[key, "unique_message"] = Violation(
                "Each message ID appears once.", "Message ID appears more than once.", duplicates
            )

        malformed = [
            event.sequence for event in deliveries
            if event.payload.get("reference") != workflow.subject["reference"]
            or event.payload.get("workflow_id") != workflow.id
            or event.payload.get("step") != key
        ]
        if malformed:
            violations[key, "payload"] = Violation(
                "Delivery payload identifies the workflow, step and business reference.",
                "Delivery payload identifiers are missing or inconsistent.", malformed,
            )

        if prior_step:
            prior_sequence = accepted.get(prior_step)
            early = [
                event.sequence for event in deliveries
                if (prior_sequence is None or event.sequence < prior_sequence)
                and accepted.get(key, 0) <= (prior_sequence or 0)
            ]
            if early:
                violations[key, "order"] = Violation(
                    f"Delivery follows acceptance of {prior_step}.",
                    "Delivery arrived before prerequisite acceptance.", early,
                )

        unavailable = [
            event.sequence for event in deliveries
            if event.outcome == "unavailable" and event.sequence > accepted.get(key, 0)
        ]
        if unavailable:
            violations[key, "availability"] = Violation(
                "The service can accept delivery.", "Service was unavailable.", unavailable
            )

        if index == len(steps) - 1 and record and record.status == "failed":
            violations[key, "notification"] = Violation(
                "The notification record confirms delivery.",
                "The notification record reports delivery failure.", sequences,
            )
    return violations


def detect(session: Session, workflow: Workflow, invariants: list[Invariant]) -> None:
    findings = observe(session, workflow)
    for rule in invariants:
        if not rule.enabled or rule.environment not in (None, workflow.environment):
            continue
        for (step, check), violation in findings.items():
            if check != rule.check or rule.step not in (None, step):
                continue
            incident = session.get(Incident, (workflow.id, rule.id, step))
            if incident is None:
                incident = Incident(
                    workflow_id=workflow.id, rule_id=rule.id, step=step, id=str(uuid4()),
                    status="open", created_at=datetime.now(UTC).isoformat(),
                )
                session.add(incident)
            incident.severity = rule.severity
            incident.expected = violation.expected
            incident.observed = violation.observed
            incident.event_sequences = violation.sequences
