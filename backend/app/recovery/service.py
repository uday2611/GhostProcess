from concurrent.futures import Future, ThreadPoolExecutor
from threading import Lock
from time import monotonic
from uuid import uuid4

from langgraph.runtime import Runtime
from sqlalchemy import select, update

from ..config import Settings
from ..graph import AgentState, agent_graph, escalation
from ..simulation.engine import lock_environment, now
from ..simulation.models import Incident, Workflow
from .contracts import ApprovalRequest, Plan, RunView
from .models import ACTIVE, Activity, Approval, RecoveryRun
from .provider import Reasoner
from .runtime import RecoveryContext, journal
from .tools import build_registry


class MissingRun(ValueError):
    pass


class Conflict(ValueError):
    pass


def view(run: RecoveryRun) -> RunView:
    return RunView(
        id=run.id, incident_id=run.incident_id, workflow_id=run.workflow_id,
        environment=run.environment, status=run.status, cancellation_requested=run.cancel_requested,
        phase=run.state.get("phase"),
        failure_reason=run.state.get("reason") if run.status == "escalated" else None,
        diagnostic=run.state.get("diagnosis"), plan=run.state.get("plan"),
        evidence=run.state.get("evidence", []),
        verification=run.state.get("verification", []),
    )


class RecoveryService:
    def __init__(
        self, sessions, settings: Settings, reasoner: Reasoner | None,
        *, pool: ThreadPoolExecutor | None = None,
    ):
        self.sessions = sessions
        self.settings = settings
        self.reasoner = reasoner
        self.registry = build_registry()
        self.pool = pool or ThreadPoolExecutor(max_workers=2, thread_name_prefix="recovery")
        self.owns_pool = pool is None
        self.jobs: set[Future] = set()
        self.job_lock = Lock()

    def submit(self, run_id: str) -> None:
        with self.job_lock:
            self.jobs = {job for job in self.jobs if not job.done()}
            self.jobs.add(self.pool.submit(self._run, run_id))

    def busy(self) -> bool:
        with self.job_lock:
            return any(not job.done() for job in self.jobs)

    def close(self) -> None:
        if self.owns_pool:
            self.pool.shutdown()

    def recover_interrupted(self) -> None:
        with self.sessions() as session:
            ids = list(session.scalars(select(RecoveryRun.id).where(
                RecoveryRun.status.in_(("queued", "running"))
            )))
        for run_id in ids:
            self._finish_interrupted(run_id, "interrupted")

    def _finish_interrupted(self, run_id: str, reason: str) -> None:
        with self.sessions() as session:
            run = session.get(RecoveryRun, run_id)
            if run is None or run.status not in ("queued", "running"):
                return
            state = dict(run.state)
            state["reason"] = "cancelled" if run.cancel_requested else reason
        ctx = self._context(run_id, 0)
        result = escalation(state, Runtime(context=ctx))
        self._save(run_id, {**state, **result})

    def start(self, incident_id: str) -> RunView:
        with self.sessions() as session:
            environment = session.scalar(select(Workflow.environment).join(Incident).where(
                Incident.id == incident_id
            ))
        if environment is None:
            raise MissingRun("Incident not found.")
        run_id = str(uuid4())
        with self.sessions.begin() as session:
            lock_environment(session, environment)
            incident = session.scalar(select(Incident).where(Incident.id == incident_id))
            if incident is None:
                raise MissingRun("Incident not found.")
            active = session.scalar(select(RecoveryRun.id).join(
                Incident, Incident.id == RecoveryRun.incident_id,
            ).where(
                RecoveryRun.workflow_id == incident.workflow_id, RecoveryRun.status.in_(ACTIVE),
                Incident.status == "open",
            ).limit(1))
            if active or incident.status != "open":
                raise Conflict("The incident is closed or the workflow already has an active recovery run.")
            state: AgentState = {
                "incident_id": incident_id, "run_id": run_id, "environment": environment,
                "evidence": [], "verification": [], "retries": 0, "iterations": 0, "tool_calls": 0,
                "time_left": self.settings.recovery_timeout_seconds, "next_node": "observation",
            }
            run = RecoveryRun(
                id=run_id, incident_id=incident_id, workflow_id=incident.workflow_id,
                environment=environment, status="queued", cancel_requested=False, state=state,
            )
            session.add(run)
            journal(session, run_id, "queued", "The recovery run was queued.")
            result = view(run)
        self.submit(run_id)
        return result

    def get(self, run_id: str) -> RunView:
        with self.sessions() as session:
            run = session.get(RecoveryRun, run_id)
            if run is None:
                raise MissingRun("Recovery run not found.")
            return view(run)

    @staticmethod
    def _lock_run(session, run_id: str) -> RecoveryRun:
        session.execute(update(RecoveryRun).where(RecoveryRun.id == run_id).values(status=RecoveryRun.status))
        run = session.get(RecoveryRun, run_id)
        if run is None:
            raise MissingRun("Recovery run not found.")
        return run

    def decide(self, run_id: str, decision: ApprovalRequest) -> RunView:
        with self.sessions.begin() as session:
            run = self._lock_run(session, run_id)
            if run.status != "awaiting_approval" or not run.state.get("plan"):
                raise Conflict("The run has no active plan awaiting approval.")
            plan = Plan.model_validate(run.state["plan"])
            if plan.id != decision.plan_id:
                raise Conflict("The approval does not target the active plan.")
            for action in plan.actions:
                if action.required_approval == "human":
                    session.add(Approval(
                        run_id=run.id, plan_id=str(plan.id), action_id=str(action.id),
                        idempotency_key=action.idempotency_key, approved=decision.approved, decided_at=now(),
                    ))
            run.status = "queued"
            state = {**run.state, "status": "running", "next_node": "authorization"}
            if not decision.approved:
                state.update(reason="approval_denied", next_node="escalation")
            run.state = state
            journal(
                session, run.id, "approval",
                "The operator approved the plan." if decision.approved else "The operator declined the plan.",
                plan_id=str(plan.id), approved=decision.approved,
            )
            result = view(run)
        self.submit(run_id)
        return result

    def cancel(self, run_id: str) -> RunView:
        with self.sessions.begin() as session:
            run = self._lock_run(session, run_id)
            if run.status not in ACTIVE:
                raise Conflict("The recovery run has already finished.")
            run.cancel_requested = True
            if run.status in ("queued", "awaiting_approval"):
                run.status = "cancelled"
                run.state = {**run.state, "status": "cancelled", "reason": "cancelled"}
            journal(session, run_id, "cancellation", "Cancellation was requested.")
            return view(run)

    def activity(self, run_id: str, after: int) -> tuple[list[dict], str]:
        with self.sessions() as session:
            run = session.get(RecoveryRun, run_id)
            events = session.scalars(select(Activity).where(
                Activity.run_id == run_id, Activity.sequence > after,
            ).order_by(Activity.sequence).limit(100))
            return [
                {"id": event.sequence, "kind": event.kind, "summary": event.summary, "run_id": run_id,
                 "created_at": event.created_at,
                 **({"phase": event.details["phase"]} if event.kind == "phase" else {}),
                 **({"tool": event.details["tool"]} if event.kind == "tool" and "tool" in event.details else {})}
                for event in events
            ], run.status

    def _context(self, run_id: str, time_left: float) -> RecoveryContext:
        return RecoveryContext(
            run_id, self.sessions, self.settings, self.registry, self.reasoner, monotonic() + time_left,
        )

    def _save(self, run_id: str, state: AgentState) -> None:
        with self.sessions.begin() as session:
            run = self._lock_run(session, run_id)
            status = state.get("status", "running")
            if status == "awaiting_approval" and run.cancel_requested:
                status = "cancelled"
                state = {**state, "status": status, "reason": status}
            run.status = status
            run.state = dict(state)
            if status != "running":
                summaries = {
                    "awaiting_approval": "The recovery run is waiting for approval.",
                    "recovered": "The recovery run completed.",
                    "escalated": "The recovery run ended with an escalation.",
                    "cancelled": "The recovery run stopped.",
                }
                journal(session, run_id, "status", summaries[status], status=status)

    def _run(self, run_id: str) -> None:
        try:
            with self.sessions.begin() as session:
                run = self._lock_run(session, run_id)
                if run.status != "queued":
                    return
                run.status = "running"
                state: AgentState = {**run.state, "status": "running"}
            ctx = self._context(run_id, state["time_left"])
            for snapshot in agent_graph.stream(
                state, context=ctx, config={"recursion_limit": 200}, stream_mode="values",
            ):
                snapshot["time_left"] = max(0.0, ctx.deadline - monotonic())
                self._save(run_id, snapshot)
        except Exception:
            self._finish_interrupted(run_id, "internal_error")
