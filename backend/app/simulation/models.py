from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class EnvironmentState(Base):
    __tablename__ = "sim_environments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    revision: Mapped[int] = mapped_column(default=0)


class Workflow(Base):
    __tablename__ = "sim_workflows"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    environment: Mapped[str] = mapped_column(ForeignKey("sim_environments.id"), index=True)
    subject: Mapped[dict[str, Any]] = mapped_column(JSON)


class Record(Base):
    __tablename__ = "sim_records"

    workflow_id: Mapped[str] = mapped_column(ForeignKey("sim_workflows.id"), primary_key=True)
    step: Mapped[str] = mapped_column(String(40), primary_key=True)
    service: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(24))
    data: Mapped[dict[str, Any]] = mapped_column(JSON)
    updated_at: Mapped[str] = mapped_column(String(40))


class Event(Base):
    __tablename__ = "sim_events"
    __table_args__ = (
        Index("ix_sim_events_workflow_sequence", "workflow_id", "sequence"),
        {"sqlite_autoincrement": True},
    )

    sequence: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    message_id: Mapped[str] = mapped_column(String(36))
    workflow_id: Mapped[str] = mapped_column(ForeignKey("sim_workflows.id"))
    step: Mapped[str] = mapped_column(String(40))
    service: Mapped[str] = mapped_column(String(40))
    outcome: Mapped[str] = mapped_column(String(24))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    occurred_at: Mapped[str] = mapped_column(String(40))


class ServiceOutage(Base):
    __tablename__ = "sim_service_outages"

    environment: Mapped[str] = mapped_column(ForeignKey("sim_environments.id"), primary_key=True)
    service: Mapped[str] = mapped_column(String(40), primary_key=True)
    unavailable_until: Mapped[str] = mapped_column(String(40))


class Incident(Base):
    __tablename__ = "sim_incidents"

    workflow_id: Mapped[str] = mapped_column(ForeignKey("sim_workflows.id"), primary_key=True)
    rule_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    step: Mapped[str] = mapped_column(String(40), primary_key=True)
    id: Mapped[str] = mapped_column(String(36), unique=True)
    severity: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(12))
    expected: Mapped[str] = mapped_column(String(300))
    observed: Mapped[str] = mapped_column(String(300))
    event_sequences: Mapped[list[int]] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40))


class EvaluationFault(Base):
    __tablename__ = "sim_evaluation_faults"

    workflow_id: Mapped[str] = mapped_column(ForeignKey("sim_workflows.id"), primary_key=True)
    fault: Mapped[str] = mapped_column(String(40))
    step: Mapped[str] = mapped_column(String(40))
    outage_seconds: Mapped[int | None]
    injected_at: Mapped[str] = mapped_column(String(40))


class Challenge(Base):
    __tablename__ = "sim_challenges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    environment: Mapped[str] = mapped_column(ForeignKey("sim_environments.id"), index=True)
    workflow_ids: Mapped[list[str]] = mapped_column(JSON)
    seed: Mapped[int]
    created_at: Mapped[str] = mapped_column(String(40))


class ChallengeFault(Base):
    __tablename__ = "sim_challenge_faults"

    challenge_id: Mapped[str] = mapped_column(ForeignKey("sim_challenges.id"), primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("sim_workflows.id"), primary_key=True)
    step: Mapped[str] = mapped_column(String(40), primary_key=True)
    fault: Mapped[str] = mapped_column(String(40))
    outage_seconds: Mapped[int | None]


class OperatorAction(Base):
    """Retained when a disposable simulation's current incidents are cleared."""

    __tablename__ = "sim_operator_actions"

    id: Mapped[int] = mapped_column(primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("sim_workflows.id"))
    environment: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(24))
    incident_id: Mapped[str | None] = mapped_column(String(36), unique=True)
    step: Mapped[str | None] = mapped_column(String(40))
    rule_id: Mapped[str | None] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[str] = mapped_column(String(40))
