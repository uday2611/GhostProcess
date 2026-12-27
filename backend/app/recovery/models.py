from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from ..simulation.models import Base


ACTIVE = ("queued", "running", "awaiting_approval")


class RecoveryRun(Base):
    __tablename__ = "recovery_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    incident_id: Mapped[str] = mapped_column(String(36), index=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("sim_workflows.id"), index=True)
    environment: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24), index=True)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    state: Mapped[dict[str, Any]] = mapped_column(JSON)


class Activity(Base):
    __tablename__ = "recovery_activity"
    __table_args__ = (
        Index("ix_recovery_activity_run_sequence", "run_id", "sequence"),
        {"sqlite_autoincrement": True},
    )

    sequence: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("recovery_runs.id"))
    kind: Mapped[str] = mapped_column(String(32))
    summary: Mapped[str] = mapped_column(String(160))
    details: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40))


class Approval(Base):
    __tablename__ = "recovery_approvals"

    run_id: Mapped[str] = mapped_column(ForeignKey("recovery_runs.id"), primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    action_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    approved: Mapped[bool]
    decided_at: Mapped[str] = mapped_column(String(40))


class AppliedAction(Base):
    __tablename__ = "recovery_applied_actions"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("recovery_runs.id"))
    result: Mapped[dict[str, Any]] = mapped_column(JSON)


class EscalationTicket(Base):
    __tablename__ = "recovery_escalation_tickets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("recovery_runs.id"), unique=True)
    reason: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[str] = mapped_column(String(40))
