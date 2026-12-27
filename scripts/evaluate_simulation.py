"""Compare persisted evaluator labels with workflow IDs reported by detection."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import build_engine
from app.simulation.models import Challenge, ChallengeFault, EvaluationFault, Incident, Workflow


def main() -> int:
    engine = build_engine(Settings())
    try:
        with Session(engine) as session:
            labels = [
                {
                    "environment": environment, "workflow_id": fault.workflow_id,
                    "fault": fault.fault, "step": fault.step, "injected_at": fault.injected_at,
                    "outage_seconds": fault.outage_seconds,
                }
                for fault, environment in session.execute(
                    select(EvaluationFault, Workflow.environment).join(Workflow)
                    .order_by(EvaluationFault.injected_at)
                )
            ]
            labels.extend(
                {
                    "environment": challenge.environment, "workflow_id": fault.workflow_id,
                    "fault": fault.fault, "step": fault.step, "injected_at": challenge.created_at,
                    "outage_seconds": fault.outage_seconds, "challenge_id": challenge.id,
                    "seed": challenge.seed,
                }
                for fault, challenge in session.execute(
                    select(ChallengeFault, Challenge).join(Challenge)
                    .order_by(Challenge.created_at, ChallengeFault.workflow_id, ChallengeFault.step)
                )
            )
            detected = set(session.scalars(select(Incident.workflow_id).distinct()))
    finally:
        engine.dispose()
    expected = {label["workflow_id"] for label in labels}
    missing = sorted(expected - detected)
    unexpected = sorted(detected - expected)
    print(json.dumps({
        "labels": labels, "detected_workflow_ids": sorted(detected),
        "missed_workflow_ids": missing, "unexpected_workflow_ids": unexpected,
    }, indent=2))
    return int(bool(missing or unexpected))


if __name__ == "__main__":
    sys.exit(main())
