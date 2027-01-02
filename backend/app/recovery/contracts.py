from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, StringConstraints

from ..llm import ProviderIssue

Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]
WriteTool = Literal[
    "replay_verified_event", "synchronize_nonfinancial_record", "retry_failed_notification",
]
RunStatus = Literal[
    "queued", "running", "awaiting_approval", "recovered", "escalated", "cancelled",
]
Phase = Literal["observation", "investigation", "diagnosis", "planning", "authorization",
                "execution", "verification"]
CauseCategory = Literal[
    "event_not_observed", "projection_mismatch", "repeated_delivery", "service_unavailable",
    "invalid_delivery", "notification_delivery_failed", "causal_order", "multiple", "undetermined",
]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always")


class ToolRequest(Schema):
    tool: Identifier
    arguments: dict[str, StrictStr | StrictInt] = Field(default_factory=dict, max_length=5)


class Investigation(Schema):
    calls: list[ToolRequest] = Field(max_length=5)
    sufficient: bool


class Diagnosis(Schema):
    category: CauseCategory = "undetermined"
    symptoms: list[ShortText] = Field(min_length=1, max_length=8)
    root_cause_hypothesis: ShortText
    supporting_evidence_ids: list[UUID] = Field(max_length=12)
    conflicting_evidence: list[UUID] = Field(max_length=12)
    confidence: float = Field(ge=0, le=1)
    missing_information: list[ShortText] = Field(max_length=8)


class Proposal(Schema):
    tool: WriteTool
    event_sequence: int = Field(gt=0, strict=True)
    evidence_id: UUID


class ProposedPlan(Schema):
    actions: list[Proposal] = Field(max_length=5)


class PreviewRecord(Schema):
    step: str
    service: str
    status: Literal["missing", "pending", "failed", "complete"]
    data: dict[str, str | int] | None = None


class PreviewDependency(Schema):
    from_step: str
    to_step: str
    proposed_update: bool


class PreviewInvariant(Schema):
    step: str
    check: str
    expected: str
    predicted: Literal["satisfied", "violated"]
    observation: str | None = None


class ActionPreview(Schema):
    baseline_fingerprint: str
    current_records: list[PreviewRecord]
    proposed_records: list[PreviewRecord]
    affected_steps: list[str]
    dependencies: list[PreviewDependency]
    invariants: list[PreviewInvariant]
    potential_consequences: list[str]
    affected_records: int
    automatic_record_limit: int
    approval_reasons: list[Literal["sensitive_step", "blast_radius"]]


class Action(Schema):
    id: UUID
    tool: WriteTool
    event_sequence: int
    evidence_id: UUID
    step: str
    preconditions: list[str]
    expected_outcomes: list[str]
    risk: Literal["low", "sensitive"]
    required_approval: Literal["automatic", "human"]
    verification_strategy: list[str]
    idempotency_key: str
    preview: ActionPreview | None = None


class Plan(Schema):
    id: UUID
    actions: list[Action]


class Diagnostic(Diagnosis):
    incident_id: UUID
    recommended_recovery_plan: Plan | None = None


class Verification(Schema):
    workflow_complete: bool
    verified_actions: list[UUID]
    remaining_invariants: list[str]
    passed: bool


class EvidenceView(Schema):
    id: UUID
    tool: Identifier
    result: dict


class StartRun(Schema):
    incident_id: UUID


class ApprovalRequest(Schema):
    plan_id: UUID
    approved: bool


class RunView(Schema):
    id: UUID
    incident_id: UUID
    workflow_id: UUID
    environment: str
    status: RunStatus
    phase: Phase | None = None
    failure_reason: str | None = None
    cancellation_requested: bool
    diagnostic: Diagnostic | None = None
    plan: Plan | None = None
    evidence: list[EvidenceView] = Field(default_factory=list)
    verification: list[Verification] = Field(default_factory=list)


class RunSummary(Schema):
    id: UUID
    incident_id: UUID
    workflow_id: UUID
    environment: str
    workflow_reference: str
    status: RunStatus
    phase: Phase | None = None
    verified: bool


class AuditTool(Schema):
    id: int
    run_id: UUID
    environment: str
    tool: str | None
    summary: str
    created_at: str


class Pattern(Schema):
    environment: str
    tool: WriteTool
    step: str
    verified_runs: int


class Analytics(Schema):
    total_runs: int
    verified_recoveries: int
    escalated_runs: int
    awaiting_approval: int
    active_investigations: int
    patterns: list[Pattern]


class ProviderStatus(Schema):
    configured: bool
    issue: ProviderIssue | None = None


class MemoryCase(Schema):
    run_id: UUID
    environment: str
    step: str
    rule_id: str
    historical_hypothesis: ShortText
    evidence_patterns: list[str]
    actions: list[str]
    outcome: Literal["verified"] = "verified"


class TimelineEvent(Schema):
    id: int
    run_id: UUID
    kind: str
    summary: str
    created_at: str
    phase: Phase | None = None
    tool: str | None = None
