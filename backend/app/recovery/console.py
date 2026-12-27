from collections import Counter

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..simulation.models import Workflow
from .contracts import Analytics, AuditTool, Pattern, RunSummary
from .models import Activity, RecoveryRun


def verified(run: RecoveryRun) -> bool:
    checks = run.state.get("verification", [])
    return run.status == "recovered" and bool(checks and checks[-1]["passed"])


def runs(session: Session, limit: int) -> list[RunSummary]:
    recent_activity = (
        select(Activity.run_id, func.max(Activity.sequence).label("latest"))
        .group_by(Activity.run_id).subquery()
    )
    active = case((RecoveryRun.status.in_(("queued", "running", "awaiting_approval")), 0), else_=1)
    rows = session.execute(
        select(RecoveryRun, Workflow).join(Workflow)
        .outerjoin(recent_activity, recent_activity.c.run_id == RecoveryRun.id)
        .order_by(active, recent_activity.c.latest.desc(), RecoveryRun.id).limit(limit)
    )
    return [
        RunSummary(
            id=run.id, incident_id=run.incident_id, workflow_id=run.workflow_id,
            workflow_reference=workflow.subject["reference"], environment=run.environment,
            status=run.status, phase=run.state.get("phase"), verified=verified(run),
        )
        for run, workflow in rows
    ]


def tool_audit(session: Session, limit: int) -> list[AuditTool]:
    rows = session.execute(
        select(Activity, RecoveryRun.environment).join(RecoveryRun)
        .where(Activity.kind.in_(("tool", "escalation")))
        .order_by(Activity.sequence.desc()).limit(limit)
    )
    return [
        AuditTool(
            id=entry.sequence, run_id=entry.run_id, environment=environment,
            tool="create_escalation_ticket" if entry.kind == "escalation" else entry.details.get("tool"),
            summary=entry.summary, created_at=entry.created_at,
        )
        for entry, environment in rows
    ]


def analytics(session: Session) -> Analytics:
    statuses = dict(session.execute(select(
        RecoveryRun.status, func.count(RecoveryRun.id),
    ).group_by(RecoveryRun.status)).all())
    patterns: Counter = Counter()
    verified_count = 0
    for run in session.scalars(select(RecoveryRun).where(RecoveryRun.status == "recovered")):
        if not verified(run):
            continue
        verified_count += 1
        action_ids = set(run.state["verification"][-1]["verified_actions"])
        keys = {
            (run.environment, action["tool"], action["step"])
            for action in run.state["plan"]["actions"] if action["id"] in action_ids
        }
        patterns.update(keys)
    return Analytics(
        total_runs=sum(statuses.values()), verified_recoveries=verified_count,
        escalated_runs=statuses.get("escalated", 0), awaiting_approval=statuses.get("awaiting_approval", 0),
        active_investigations=statuses.get("queued", 0) + statuses.get("running", 0),
        patterns=[
            Pattern(environment=key[0], tool=key[1], step=key[2], verified_runs=count)
            for key, count in sorted(patterns.items(), key=lambda item: (-item[1], item[0]))
        ],
    )
