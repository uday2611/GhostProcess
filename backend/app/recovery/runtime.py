from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from queue import Empty, Queue
from threading import Thread
from time import monotonic
from uuid import uuid4

from openai import APIConnectionError, APIError, APITimeoutError, InternalServerError, RateLimitError
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from ..config import Settings
from ..simulation.detection import observe
from ..simulation.engine import lock_environment, now
from ..simulation.models import Event, Incident, Record, Workflow
from .contracts import Action, ActionPreview, Plan, Proposal, Verification
from .models import Activity, AppliedAction, Approval, RecoveryRun
from .policy import PolicyBlocked, action_key, prepare_action
from .preview import capture, changed_steps, project, sandbox
from .provider import Reasoner
from .tools import Registry, Scope, ToolOutputError, identifiers_match


class RunStopped(Exception):
    pass


MODEL_ATTEMPTS = 3


def describe_errors(error: ValidationError) -> list[str]:
    """Name the invalid fields without repeating the model's output."""
    return [
        f"{'.'.join(str(part) for part in item['loc']) or 'response'}: {item['msg']}"
        for item in error.errors(include_input=False, include_url=False, include_context=False)[:8]
    ]


def journal(session: Session, run_id: str, kind: str, summary: str, **details: object) -> None:
    session.add(Activity(
        run_id=run_id, kind=kind, summary=summary, details=details, created_at=now(),
    ))


@dataclass
class RecoveryContext:
    run_id: str
    sessions: sessionmaker
    settings: Settings
    registry: Registry
    reasoner: Reasoner
    deadline: float

    def log(self, kind: str, summary: str, **details: object) -> None:
        with self.sessions.begin() as session:
            journal(session, self.run_id, kind, summary, **details)

    @contextmanager
    def scope(self) -> Iterator[Scope]:
        with self.sessions() as session:
            run = session.get(RecoveryRun, self.run_id)
            workflow = session.get(Workflow, run.workflow_id)
            yield Scope(session, run, workflow)

    def guard(self) -> None:
        with self.sessions() as session:
            if session.scalar(select(RecoveryRun.cancel_requested).where(RecoveryRun.id == self.run_id)):
                raise RunStopped("cancelled")
        if monotonic() >= self.deadline:
            raise RunStopped("timeout")

    def ask(self, schema, payload, check: Callable[..., str | None] | None = None):
        """Request structured output and let the model correct an invalid answer."""
        for attempt in range(1, MODEL_ATTEMPTS + 1):
            try:
                result = self._request(schema, payload)
                problem = check(result) if check else None
                if problem is None:
                    return result
                problems = [problem]
            except ValidationError as error:
                problems = describe_errors(error)
            self.log(
                "model", "The model returned an invalid answer.",
                schema=schema.__name__, attempt=attempt, problems=problems,
            )
            payload = {**payload, "correction": {
                "message": "Your previous answer was rejected. Fix these problems and return the full JSON object.",
                "problems": problems,
            }}
        raise RunStopped("invalid_model_output")

    def _request(self, schema, payload):
        self.guard()
        results: Queue = Queue(maxsize=1)

        def request() -> None:
            try:
                results.put(self.reasoner.structured(schema, payload, max(0.01, self.deadline - monotonic())))
            except Exception as error:
                results.put(error)

        # Only the model request uses this thread. A late response has no access to tools or storage.
        Thread(target=request, daemon=True).start()
        while True:
            self.guard()
            try:
                result = results.get(timeout=min(0.1, max(0.01, self.deadline - monotonic())))
            except Empty:
                continue
            self.guard()
            if isinstance(result, Exception):
                if isinstance(result, (TimeoutError, APITimeoutError)):
                    raise RunStopped("timeout")
                if isinstance(result, ValidationError):
                    raise result
                if isinstance(result, RateLimitError):
                    raise RunStopped("provider_rate_limited")
                if isinstance(result, (APIConnectionError, InternalServerError)):
                    raise RunStopped("provider_unavailable")
                if isinstance(result, APIError):
                    raise RunStopped("provider_error")
                raise RunStopped("internal_error")
            return schema.model_validate(result)

    def read(self, name: str, arguments: dict) -> dict | None:
        self.guard()
        try:
            with self.scope() as scope:
                result = self.registry.dispatch(scope, name, arguments, "read")
        except ToolOutputError:
            self.log("tool", "A read tool returned invalid data.", tool=name, outcome="invalid_output")
            return None
        except ValueError:
            self.log("tool", "A read tool request was rejected.", tool=name, outcome="rejected")
            return None
        evidence = {"id": str(uuid4()), "tool": name, "result": result.model_dump(mode="json")}
        self.log("tool", "A read tool returned evidence.", arguments=arguments, **evidence)
        return evidence

    def describe_plan(self, proposals: list[Proposal], evidence: list[dict]) -> Plan:
        actions = []
        with self.scope() as scope, sandbox(scope) as isolated:
            for proposal in proposals:
                action = prepare_action(isolated, proposal, evidence)
                preview = project(isolated, action, self.settings.recovery_auto_max_affected_records)
                actions.append(action.model_copy(update={
                    "preview": preview,
                    "required_approval": "human" if preview.approval_reasons else "automatic",
                }))
        if len({action.step for action in actions}) != len(actions):
            raise PolicyBlocked("Each step can appear at most once in a plan.")
        self.log(
            "preview", "An isolated counterfactual and blast radius were recorded.",
            footprints=[{"action_id": str(action.id), "records": action.preview.affected_records,
                         "approval_reasons": action.preview.approval_reasons} for action in actions],
        )
        return Plan(id=uuid4(), actions=actions)

    @staticmethod
    def validate_active(scope: Scope) -> None:
        incident = scope.session.scalar(select(Incident).where(Incident.id == scope.run.incident_id))
        if incident is None or incident.status != "open":
            raise PolicyBlocked("The source incident is no longer open.")

    @staticmethod
    def check_binding(scope: Scope, plan: Plan, action: Action, preview: ActionPreview) -> str:
        key = action_key(scope.workflow.id, action.tool, action.event_sequence)
        required = "human" if preview.approval_reasons else "automatic"
        if action.preview != preview or action.idempotency_key != key or action.required_approval != required:
            raise PolicyBlocked("The action no longer matches its authorization.")
        if required == "human":
            approval = scope.session.get(Approval, (scope.run.id, str(plan.id), str(action.id)))
            if approval is None:
                return "pending"
            if not approval.approved or approval.idempotency_key != key:
                raise PolicyBlocked("The action has no matching human approval.")
        return "authorized"

    def authorize(self, plan: Plan) -> bool:
        with self.scope() as scope:
            self.validate_active(scope)
            with sandbox(scope) as isolated:
                decisions = [
                    self.check_binding(scope, plan, action, project(
                        isolated, action, self.settings.recovery_auto_max_affected_records,
                    ))
                    for action in plan.actions
                ]
        pending = "pending" in decisions
        self.log(
            "authorization", "The plan requires human approval." if pending else "The policy authorized the plan.",
            plan_id=str(plan.id), decisions=decisions,
        )
        return not pending

    def execute(self, plan: Plan, action: Action, environment: str) -> None:
        self.guard()
        with self.sessions.begin() as session:
            lock_environment(session, environment)
            run = session.scalar(select(RecoveryRun).where(
                RecoveryRun.id == self.run_id
            ).with_for_update())
            if run.cancel_requested:
                raise RunStopped("cancelled")
            if monotonic() >= self.deadline:
                raise RunStopped("timeout")
            scope = Scope(session, run, session.get(Workflow, run.workflow_id))
            self.validate_active(scope)
            prior = session.get(AppliedAction, action.idempotency_key)
            if prior is not None:
                journal(session, run.id, "tool", "An existing action result was reused.", action_id=str(action.id))
                return
            with sandbox(scope) as isolated:
                preview = project(isolated, action, self.settings.recovery_auto_max_affected_records)
            if self.check_binding(scope, plan, action, preview) != "authorized":
                raise PolicyBlocked("Human approval is required before execution.")
            if monotonic() >= self.deadline:
                raise RunStopped("timeout")
            before = capture(scope)
            result = self.registry.dispatch(scope, action.tool, {"event_sequence": action.event_sequence}, "write")
            after = capture(scope)
            if not set(changed_steps(before, after)).issubset(preview.affected_steps):
                raise PolicyBlocked("Execution exceeded the previewed blast radius.")
            outcome = result.model_dump(mode="json")
            session.add(AppliedAction(key=action.idempotency_key, run_id=run.id, result=outcome))
            journal(
                session, run.id, "tool", "An authorized simulation action was applied.",
                tool=action.tool, action_id=str(action.id), event_sequence=action.event_sequence, result=outcome,
            )

    def verify(self, plan: Plan, environment: str) -> Verification:
        self.guard()
        with self.sessions.begin() as session:
            lock_environment(session, environment)
            run = session.scalar(select(RecoveryRun).where(RecoveryRun.id == self.run_id).with_for_update())
            if run.cancel_requested:
                raise RunStopped("cancelled")
            scope = Scope(session, run, session.get(Workflow, run.workflow_id))
            self.validate_active(scope)
            observations = observe(session, scope.workflow)
            records = {
                row.step: row for row in session.scalars(
                    select(Record).where(Record.workflow_id == scope.workflow.id)
                )
            }
            sources = list(session.scalars(select(Event).where(
                Event.workflow_id == scope.workflow.id, Event.outcome == "accepted",
            )))

            def projection_ok(step) -> bool:
                record = records.get(step.id)
                return bool(record and record.status == "complete" and record.service == step.service
                            and record.data.get("reference") == scope.workflow.subject["reference"])

            verified = [
                action.id for action in plan.actions
                if projection_ok(next(step for step in scope.steps if step.id == action.step))
                and any(
                    event.step == action.step and event.service == records[action.step].service
                    and identifiers_match(event, scope.workflow)
                    and (
                        event.sequence == action.event_sequence
                        if action.tool == "synchronize_nonfinancial_record"
                        else event.payload.get("replayed_from") == action.event_sequence
                    )
                    for event in sources
                )
            ]
            complete = all(projection_ok(step) for step in scope.steps)
            result = Verification(
                workflow_complete=complete, verified_actions=verified,
                remaining_invariants=[f"{step}:{check}" for step, check in observations],
                passed=complete and not observations and len(verified) == len(plan.actions),
            )
            if monotonic() >= self.deadline:
                raise RunStopped("timeout")
            if result.passed:
                for incident in session.scalars(select(Incident).where(
                    Incident.workflow_id == scope.workflow.id, Incident.status == "open",
                )):
                    incident.status = "resolved"
                # Publish verified success atomically with incident resolution.
                run.status = "recovered"
                snapshot = dict(run.state)
                snapshot["verification"] = [*snapshot.get("verification", []), result.model_dump(mode="json")]
                run.state = snapshot
            journal(
                session, run.id, "verification",
                "Independent verification confirmed recovery." if result.passed else "Independent verification found remaining inconsistencies.",
                result=result.model_dump(mode="json"),
            )
            return result

    def escalate(self, reason: str) -> bool:
        with self.sessions.begin() as session:
            session.execute(update(RecoveryRun).where(
                RecoveryRun.id == self.run_id,
            ).values(status=RecoveryRun.status))
            run = session.get(RecoveryRun, self.run_id)
            if run.cancel_requested:
                return False
            scope = Scope(session, run, session.get(Workflow, run.workflow_id))
            result = self.registry.dispatch(scope, "create_escalation_ticket", {"reason": reason}, "internal")
            journal(
                session, run.id, "escalation", "An unresolved case was escalated for human review.",
                reason=reason, **result.model_dump(mode="json"),
            )
            return True
