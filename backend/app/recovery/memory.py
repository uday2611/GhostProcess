from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .contracts import MemoryCase
from .models import Activity, RecoveryRun


def verified_cases(session: Session, environment: str | None = None, limit: int = 50) -> list[MemoryCase]:
    last_activity = (
        select(Activity.run_id, func.max(Activity.sequence).label("latest"))
        .where(Activity.kind == "verification").group_by(Activity.run_id).subquery()
    )
    statement = select(RecoveryRun).join(last_activity, last_activity.c.run_id == RecoveryRun.id).where(
        RecoveryRun.status == "recovered"
    )
    if environment is not None:
        statement = statement.where(RecoveryRun.environment == environment)
    cases = []
    for run in session.scalars(statement.order_by(last_activity.c.latest.desc()).limit(limit)):
        snapshot = run.state
        verification = snapshot.get("verification", [])
        diagnosis = snapshot.get("diagnosis")
        if not verification or not verification[-1]["passed"] or not diagnosis:
            continue
        observation = snapshot["observation"]
        patterns = {
            f"{event['step']}:{event['outcome']}"
            for evidence in snapshot.get("evidence", [])
            for event in evidence["result"].get("events", [])
        }
        verified_ids = set(verification[-1]["verified_actions"])
        cases.append(MemoryCase(
            run_id=run.id, environment=run.environment, step=observation["step"],
            rule_id=observation["rule"], historical_hypothesis=diagnosis["root_cause_hypothesis"],
            evidence_patterns=sorted(patterns)[:12],
            actions=sorted({
                action["tool"] for action in snapshot["plan"]["actions"] if action["id"] in verified_ids
            }),
        ))
    return cases


def similar_cases(
    session: Session, environment: str, step: str, rule: str, patterns: set[str],
) -> list[MemoryCase]:
    def score(case: MemoryCase) -> int:
        return 3 * (case.step == step) + 2 * (case.rule_id == rule) + len(patterns.intersection(case.evidence_patterns))

    candidates = verified_cases(session, environment, limit=100)
    return sorted((case for case in candidates if score(case)), key=score, reverse=True)[:5]
