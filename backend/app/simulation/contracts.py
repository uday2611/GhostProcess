from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

EnvironmentId = Literal["education", "e-commerce", "recruitment"]
Fault = Literal[
    "dropped_webhook", "stale_state", "missing_record", "duplicate_event",
    "service_outage", "failed_notification", "out_of_order", "malformed_payload",
]
Severity = Literal["low", "medium", "high"]
Fields = dict[str, str | int]


class ReadModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class StepView(ReadModel):
    id: str
    service: str


class EnvironmentView(BaseModel):
    id: EnvironmentId
    name: str
    steps: list[StepView]


class RecordView(ReadModel):
    step: str
    service: str
    status: Literal["complete", "pending", "failed"]
    data: Fields
    updated_at: str


class WorkflowView(BaseModel):
    id: UUID
    environment: EnvironmentId
    subject: Fields
    status: Literal["complete", "stalled"]
    current_step: str | None
    records: list[RecordView]


class EventView(ReadModel):
    sequence: int
    message_id: UUID
    workflow_id: UUID
    step: str
    service: str
    outcome: Literal["accepted", "ignored", "unavailable", "rejected", "failed"]
    payload: Fields
    occurred_at: str


class ServiceView(BaseModel):
    service: str
    status: Literal["healthy", "unavailable"]
    unavailable_until: str | None


class IncidentView(ReadModel):
    id: UUID
    workflow_id: UUID
    rule_id: str
    step: str
    severity: Severity
    status: Literal["open", "resolved", "closed"]
    expected: str
    observed: str
    event_sequences: list[int]
    created_at: str


class CloseIncidentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str = Field(min_length=1, max_length=500)


class WorkflowResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    incident_id: UUID | None = None


class OperatorActionView(ReadModel):
    id: int
    workflow_id: UUID
    environment: EnvironmentId
    action: Literal["incident_closed", "workflow_reset"]
    incident_id: UUID | None
    step: str | None
    rule_id: str | None
    reason: str
    created_at: str


class FailureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_id: UUID
    fault: Fault
    step: str | None = Field(default=None, min_length=1, max_length=40)
    outage_seconds: int | None = Field(default=None, ge=1, le=3600)


class FailureResponse(BaseModel):
    workflow_id: UUID


class ResetResponse(BaseModel):
    environment: EnvironmentId
    workflow_count: int


class ChallengeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)


class ChallengeView(ReadModel):
    id: UUID
    environment: EnvironmentId
    workflow_ids: list[UUID]
