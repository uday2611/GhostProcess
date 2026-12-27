from uuid import NAMESPACE_URL, uuid4, uuid5

from .contracts import Action, Proposal
from .tools import Scope, identifiers_match
from ..simulation.engine import active_outages
from ..simulation.models import Event, Record

LOW_RISK_STEPS = {
    "receipt_generated", "assessment_completed", "confirmation_sent",
    "customer_notified", "candidate_notified",
}
SENSITIVE_STEPS = {"erp_updated", "ats_updated", "assessment_assigned"}


class PolicyBlocked(ValueError):
    pass


def classify(scope: Scope, tool: str, sequence: int) -> tuple[Event, bool]:
    event = scope.session.get(Event, sequence)
    if event is None or event.workflow_id != scope.workflow.id or not identifiers_match(event, scope.workflow):
        raise PolicyBlocked("An intact source event from this workflow is required.")
    step = next((step for step in scope.steps if step.id == event.step), None)
    if step is None or event.service != step.service:
        raise PolicyBlocked("The source event does not match the service catalog.")
    if step.id not in LOW_RISK_STEPS | SENSITIVE_STEPS:
        raise PolicyBlocked("This workflow step is outside the permitted write scope.")
    if step.service in active_outages(scope.session, scope.workflow.environment):
        raise PolicyBlocked("The target service is unavailable.")
    prerequisites = scope.steps[:scope.steps.index(step)]
    for prerequisite in prerequisites:
        record = scope.session.get(Record, (scope.workflow.id, prerequisite.id))
        if (
            record is None or record.status != "complete"
            or record.data.get("reference") != scope.workflow.subject["reference"]
        ):
            raise PolicyBlocked("The workflow prerequisites are incomplete.")
    target = scope.session.get(Record, (scope.workflow.id, step.id))
    if target and target.data.get("reference") != scope.workflow.subject["reference"]:
        raise PolicyBlocked("The existing target projection has a conflicting reference.")
    if target and target.status == "complete":
        raise PolicyBlocked("The target projection is already complete.")
    if tool == "synchronize_nonfinancial_record":
        allowed = event.outcome == "accepted" and (target is None or target.status == "pending")
    elif tool == "retry_failed_notification":
        allowed = (
            step.service == "notification_service" and event.outcome == "failed"
            and target is not None and target.status == "failed"
        )
    elif tool == "replay_verified_event":
        allowed = event.outcome in ("unavailable", "rejected") and target is None
    else:
        allowed = False
    if not allowed:
        raise PolicyBlocked("The source and target do not satisfy this tool's preconditions.")
    return event, step.id in SENSITIVE_STEPS


def action_key(workflow_id: str, tool: str, sequence: int) -> str:
    return str(uuid5(NAMESPACE_URL, f"ghostprocess-repair/{workflow_id}/{tool}/{sequence}"))


def prepare_action(scope: Scope, proposal: Proposal, evidence: list[dict]) -> Action:
    result = next((item for item in evidence if item["id"] == str(proposal.evidence_id)), None)
    if result is None or not any(
        event["sequence"] == proposal.event_sequence and event["identifiers_match"]
        for event in result["result"].get("events", [])
    ):
        raise PolicyBlocked("The action must cite collected, matching event evidence.")
    event, sensitive = classify(scope, proposal.tool, proposal.event_sequence)
    return Action(
        id=uuid4(), tool=proposal.tool, event_sequence=event.sequence, evidence_id=proposal.evidence_id,
        step=event.step, idempotency_key=action_key(scope.workflow.id, proposal.tool, event.sequence),
        risk="sensitive" if sensitive else "low", required_approval="human" if sensitive else "automatic",
        preconditions=[
            "Source event belongs to this workflow and agrees with its reference and service.",
            "Prerequisite projections are complete and the target service is available.",
            "Source outcome and current target state permit this tool.",
        ],
        expected_outcomes=[f"{event.step} has a complete, matching projection."],
        verification_strategy=[
            "Query the persisted target projection and accepted delivery history independently.",
            "Recompute cross-system invariants and confirm completion of the workflow.",
        ],
    )
