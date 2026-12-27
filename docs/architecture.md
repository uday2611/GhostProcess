# GhostProcess AI architecture

The React console calls FastAPI over HTTP. SQLAlchemy persists the simulations and recovery records. LangGraph coordinates the recovery lifecycle and the configured provider supplies structured investigation and planning decisions. The earlier phase sections document how these components were introduced.

## Agent graph and state

`Intake → Gather evidence → Propose action → Await approval → Execute → Verify → Record outcome`

Intake opens an incident and starts a workflow run. Evidence gathering records provenance. Planning returns a proposal referencing registry capabilities. Approval pauses the run, and rejection, expiry, or a stale proposal sends the run back to planning or closes it without execution. Before execution, the application validates the approval against the current proposal and records an execution intent with an idempotency key. Verification checks the expected outcome against observations. An inconclusive or failed check sends the incident to review. Recording an outcome updates the incident, appends an event, and may create reviewed recovery memory.

| State field | Type and purpose |
| --- | --- |
| `incident_id`, `run_id` | UUID references |
| `phase` | Current workflow stage |
| `evidence_ids` | Ordered list of evidence UUIDs |
| `proposal_id`, `approval_id` | Nullable references to the current action and decision |
| `verification_ids` | Ordered list of verification UUIDs |
| `last_error` | Nullable redacted failure details |

Workflow state contains references and redacted metadata. Persist workflow checkpoints by run ID. Load records by ID at the boundary where they are needed. Keep credentials and raw tool outputs outside graph state and LLM context. Treat incident text, evidence, and model output as untrusted data. The backend owns state transitions and authorization.

## Tool registry

Each registry entry declares a stable name and version, a purpose, typed input and output schemas, required permissions, an effect classification (read-only or state-changing), timeout, and handler. Validate input and permissions before dispatch and redact results before persistence. State-changing tools require a bound approval and idempotency key. The application selects handlers from the registry. Phase 0 registers no tools.

## Domain models

Use UUIDs for record identifiers and UTC timestamps. Store actor references with decisions and events.

| Model | Fields and lifecycle |
| --- | --- |
| Incident | `id`, `title`, `summary`, `severity`, `status`, `created_at`, `updated_at`. Status moves from open to investigating, then to resolved or closed. Reopen with an audited transition. |
| Workflow | `id`, `incident_id`, `graph_version`, `phase`, `status`, `checkpoint_ref`, `started_at`, `updated_at`, `finished_at`. Status is running, awaiting approval, succeeded, failed, or cancelled. One incident can have multiple runs. |
| Event | `id`, `incident_id`, optional `run_id`, `sequence`, `type`, `actor_id`, `occurred_at`, `payload`. Append events in incident sequence order. Record redacted changes and decisions with the corresponding state updates. |
| Evidence | `id`, `incident_id`, `run_id`, `source`, `collected_at`, `summary`, `artifact_ref`, `sensitivity`. Store provenance and reference controlled artifact storage. |
| Action approval | `id`, `incident_id`, `run_id`, `proposal_id`, `tool_name`, `tool_version`, `target_ref`, `arguments_digest`, `status`, `requested_at`, `expires_at`, optional `decided_by`, `decided_at`, and `reason`. Status is pending, approved, rejected, or expired. Bind approval to the exact proposal, tool, target, and arguments. Record a single auditable decision and guard dispatch against concurrent reuse. |
| Verification | `id`, `run_id`, `action_id`, `criterion`, `expected_outcome`, `observed_outcome`, `evidence_ids`, `status`, `checked_at`. Status is passed, failed, or inconclusive. Store each check and the observations that support it. |
| Recovery memory | `id`, `source_incident_id`, `source_run_id`, `scope`, `symptoms`, `resolution_summary`, `verification_ids`, `reviewed_by`, `reviewed_at`, optional `retired_at`. Capture reviewed lessons with verified outcomes and provenance. Retrieved records inform planning and carry no execution permissions. |

An action proposal records its ID, incident and run IDs, tool name and version, normalized arguments, target, rationale, and expected outcome. Persist it before requesting approval. Any change to the bound inputs creates a new proposal and requires a new decision.

## Phase 0 boundaries

FastAPI exposes the documented health route. SQLAlchemy takes its URL from backend settings. The graph uses the reference-based state schema above and runs directly from start to end. The LLM adapter defaults to disabled and supports configuration for an OpenAI-compatible endpoint. Provider construction and calls are separate from API liveness.

## Phase 1 simulation

Each environment defines an ordered service path and two fictional business subjects. The runner publishes notices, validates prerequisites and payload identifiers at delivery, and stores per-service projections. Workflow status is derived from the contiguous completed projections. Each delivery has a message ID and sequence. Redelivery preserves the message ID and leaves a single projection. No external calls are made.

SQLAlchemy maintains separate tables for workflows, projections, events, service outages, incidents, and evaluation labels. Startup creates the Phase 1 tables and seeds only new environments. Bearer-authorized injection replays the selected workflow with the requested perturbation. In one transaction it replaces that workflow's baseline observations, persists the resulting service records and events, runs detection, and records the evaluator label. Healthy sibling workflows keep their history. An outage affects the selected environment's service until its configured deadline. The failed delivery stays in history after service health returns. A scoped reset restores the stable fixture IDs, rebuilds healthy observations, and clears that environment's labels and incidents. Event sequences continue across reset.

The detector consumes persisted events and projections. Its checks cover expected progress, projection consistency, message uniqueness, payload identity, causal order, service availability at delivery, and notification delivery. A single fault can violate multiple rules. Incident identity is unique per workflow, rule, and step. Detection runs on settled synchronous replays.

To override the default rules, set `GHOSTPROCESS_SIMULATION_INVARIANTS` to a JSON array. Each rule has a unique `id`, a `check` (`progress`, `projection`, `unique_message`, `payload`, `order`, `availability`, or `notification`), optional `environment` and `step` filters, optional `severity` (`low`, `medium`, or `high`), and optional `enabled`. For example, `[{"id":"receipt_projection","check":"projection","environment":"education","step":"receipt_generated","severity":"high"}]` checks one education projection. Restart to load a changed configuration. Existing incident snapshots persist until reset.

Ground-truth labels live in an evaluator-only table. The observation API and detector use event and record schemas without that table. Grant the agent only the read-only HTTP operations and keep operator credentials, the database, and the evaluation script on the trusted side of that boundary.

## Phase 2 recovery

The LangGraph recovery graph runs observation, investigation, diagnosis, planning, authorization, execution, verification, and escalation. It persists run snapshots, evidence, tool results, and operator decisions in SQLAlchemy. Investigation loops over model-selected typed reads. The model receives only the scoped synthetic incident, relevant tool schemas, redacted evidence, and safety constraints. Its diagnostic and plan proposals use validated JSON schemas. The operator API exposes those structured results separately from SSE. SSE reports fixed summaries with replayable event IDs.

The registry distinguishes scoped reads, proposed writes, and the system-only escalation tool. The authorization policy checks the observed event and current projections against the service catalog and permitted step list. ERP, ATS, and assessment-assignment projection repairs require operator approval of the exact action identifiers and idempotency keys. Other permitted actions can repair a notification, receipt, or assessment result within the simulation. A permitted action may continue an unattempted local receipt or notification step once prerequisites are complete. Payment, order, and refund transitions have no recovery write permissions.

Execution rechecks approval and observable preconditions inside the write transaction. Idempotency records commit with the update. A separate verification transaction reads persisted projections and accepted delivery history, checks replay provenance, and recomputes workflow invariants. It resolves incidents only after observing completed projections and satisfied checks. Historical failed deliveries remain available for investigation, and evaluator labels remain independent. Recovery memory surfaces verified patterns from prior runs in the same environment.

Each run has a bounded number of model-selected tool calls and investigation iterations, a bounded verification retry count, and a deadline covering active execution. One tool call is reserved for escalation. Cancellation prevents new writes once recorded and leaves previously committed changes available for review. Pending approvals survive a restart. Runs interrupted while queued or running are escalated on startup so an operator can inspect recorded outcomes before making another attempt.

## Phase 4 challenges and previews

Challenge mode uses a seed to choose targets and a combination of observable faults across two seeded workflows. One workflow receives a compound fault that includes a duplicate delivery. The second receives a separate terminal-step fault. Historical duplicate delivery remains detectable and can require escalation even if a later projection is repaired. The challenge and evaluator tables preserve seed and ground truth. The observation API, recovery tools, and agent prompts use workflow records and events only.

Planning copies the affected workflow, events, records, and service availability into an in-memory SQLite sandbox and applies the canonical simulation transitions in plan order. The preview records changed projections, affected dependency links, and predicted invariants. Authorization requires human review if a sensitive step is involved or the number of changed projections for an action exceeds `GHOSTPROCESS_RECOVERY_AUTO_MAX_AFFECTED_RECORDS`. Execution recomputes the preview under the environment lock and compares its baseline and footprint with the binding in the persisted plan. The write transaction rolls back changes to scoped steps outside that forecast. Independent verification still reads the actual workflow after execution.

Recovery memory retrieves prior verified cases from durable run snapshots. It ranks cases in the same environment by matching workflow step, invariant, and observed event signatures. A past hypothesis supports investigation. The policy continues to require verified event evidence from the current workflow. Case replay and reports read recorded snapshots and journal entries without invoking the graph or simulation tools.
