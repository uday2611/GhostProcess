import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..simulation.models import Incident, OperatorAction, Workflow
from .models import Activity, RecoveryRun


def render(session: Session, run: RecoveryRun) -> str:
    workflow = session.get(Workflow, run.workflow_id)
    incident = session.scalar(select(Incident).where(Incident.id == run.incident_id))
    state = run.state
    observation = state.get("observation", {})
    diagnostic = state.get("diagnosis") or {}
    plan = state.get("plan") or {}
    verification = state.get("verification", [])
    lines = [
        "GhostProcess AI investigation report", "Simulation case",
        "", "INCIDENT DETAILS",
        f"Run: {run.id}", f"Incident: {run.incident_id}", f"Environment: {run.environment}",
        f"Workflow: {workflow.subject['reference'] if workflow else run.workflow_id}",
        f"Run status: {run.status}",
        f"Step: {observation.get('step') or (incident.step if incident else 'Unavailable')}",
        f"Invariant: {observation.get('rule') or (incident.rule_id if incident else 'Unavailable')}",
        f"Expected: {observation.get('expected') or (incident.expected if incident else 'Unavailable')}",
        f"Observed: {observation.get('observed') or (incident.observed if incident else 'Unavailable')}",
        "", "TIMELINE",
    ]
    activities = list(session.scalars(select(Activity).where(
        Activity.run_id == run.id,
    ).order_by(Activity.sequence)))
    for item in activities:
        context = item.details.get("phase") or item.details.get("tool")
        suffix = f" ({context})" if context else ""
        lines.append(f"{item.created_at} [{item.kind}{suffix}] {item.summary}")
    if not activities:
        lines.append("No activity recorded.")
    lines.extend(["", "EVIDENCE"])
    for evidence in state.get("evidence", []):
        lines.extend([f"{evidence['id']} — {evidence['tool']}",
                      json.dumps(evidence["result"], indent=2, ensure_ascii=False)])
    if not state.get("evidence"):
        lines.append("No evidence recorded.")
    lines.extend(["", "ROOT-CAUSE HYPOTHESIS", diagnostic.get("root_cause_hypothesis", "No hypothesis recorded.")])
    if diagnostic:
        lines.extend([
            f"Confidence estimate: {diagnostic['confidence']:.0%}",
            "Symptoms: " + "; ".join(diagnostic["symptoms"]),
            "Supporting evidence: " + (", ".join(diagnostic["supporting_evidence_ids"]) or "None"),
            "Conflicting evidence: " + (", ".join(diagnostic["conflicting_evidence"]) or "None"),
        ])
    lines.extend(["", "RECOVERY ACTIONS"])
    proposed = plan.get("actions", [])
    for action in proposed:
        lines.append(
            f"Proposed {action['tool']} on {action['step']} using event {action['event_sequence']}. "
            f"Approval: {action['required_approval']}."
        )
    for item in activities:
        if item.kind == "tool" and "event_sequence" in item.details and "result" in item.details:
            lines.append(f"Executed {item.details['tool']} using event {item.details['event_sequence']}.")
        if item.kind in ("approval", "escalation"):
            lines.append(item.summary)
    if not proposed:
        lines.append("No final plan recorded.")
    lines.extend(["", "VERIFICATION RESULTS"])
    for attempt, result in enumerate(verification, 1):
        lines.append(
            f"Attempt {attempt}: {'passed' if result['passed'] else 'failed'}; "
            f"{len(result['verified_actions'])} verified actions; remaining invariants: "
            f"{', '.join(result['remaining_invariants']) or 'none recorded'}."
        )
    if not verification:
        lines.append("No independent verification result recorded.")
    lines.extend([
        "", "REMAINING LIMITATIONS",
        "The evidence and any verification apply to this simulated workflow.",
        "The diagnostic hypothesis is probabilistic. Counterfactual estimates describe the isolated preview.",
    ])
    if state.get("reason") and run.status in ("cancelled", "escalated"):
        lines.append(f"Unresolved reason: {state['reason']}.")
    lines.extend(diagnostic.get("missing_information", []))
    closure = session.scalar(select(OperatorAction).where(OperatorAction.incident_id == run.incident_id))
    if closure:
        lines.extend(["", "OPERATOR DECISION", f"Closed without resolution at {closure.created_at}.",
                      "Reason: " + json.dumps(closure.reason, ensure_ascii=False)])
    return "\n".join(lines) + "\n"
