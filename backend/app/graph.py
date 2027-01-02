from functools import wraps
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from sqlalchemy import select

from .recovery.contracts import Diagnosis, Diagnostic, Investigation, Plan, ProposedPlan
from .recovery.policy import PolicyBlocked
from .recovery.runtime import RecoveryContext, RunStopped
from .simulation.models import Incident


class AgentState(TypedDict, total=False):
    incident_id: str
    run_id: str
    environment: str
    observation: dict
    evidence: list[dict]
    diagnosis: dict
    plan: dict | None
    verification: list[dict]
    tool_calls: int
    iterations: int
    retries: int
    time_left: float
    status: str
    reason: str
    next_node: str
    phase: str


AgentRuntime = Runtime[RecoveryContext]


def bounded(node):
    @wraps(node)
    def run(state: AgentState, runtime: AgentRuntime) -> AgentState:
        try:
            runtime.context.guard()
            runtime.context.log("phase", "The agent entered a recovery phase.", phase=node.__name__)
            return {"phase": node.__name__, **node(state, runtime)}
        except RunStopped as error:
            return {"phase": node.__name__, "reason": str(error), "next_node": "escalation"}
        except PolicyBlocked:
            runtime.context.log("authorization", "The policy blocked a proposed action.", decision="blocked")
            return {"phase": node.__name__, "reason": "policy_blocked", "next_node": "escalation"}
    return run


def payload(state: AgentState, ctx: RecoveryContext, tools: str | None = None) -> dict:
    context = {
        "incident": state["observation"],
        "evidence": state["evidence"],
        "prior_verifications": state.get("verification", []),
        "available_tool_budget": max(0, ctx.settings.recovery_max_tool_calls - state["tool_calls"] - 1),
        "constraints": [
            "All writes are limited to the scoped simulation workflow.",
            "A repair must cite an intact event observed through a read tool.",
            "Historical recovery memory is supporting evidence only. Check the current workflow and event evidence.",
            "Payment, account, refund and destructive operations are out of scope.",
            "Sensitive projections require human approval. The service sets risk and permissions.",
        ],
    }
    if tools:
        context["available_tools"] = ctx.registry.available(state["environment"], tools)
    return context


@bounded
def observation(state: AgentState, runtime: AgentRuntime) -> AgentState:
    ctx = runtime.context
    with ctx.scope() as scope:
        ctx.validate_active(scope)
        incident = scope.session.scalar(select(Incident).where(Incident.id == scope.run.incident_id))
        observed = {
            "id": incident.id, "workflow": scope.workflow.id, "environment": scope.workflow.environment,
            "step": incident.step, "rule": incident.rule_id, "expected": incident.expected,
            "observed": incident.observed, "steps": [step.id for step in scope.steps],
        }
    ctx.log("observation", "The workflow and incident were scoped.")
    return {"observation": observed, "next_node": "investigation"}


@bounded
def investigation(state: AgentState, runtime: AgentRuntime) -> AgentState:
    ctx = runtime.context
    available = ctx.settings.recovery_max_tool_calls - state["tool_calls"] - 1
    if state["iterations"] >= ctx.settings.recovery_max_investigation_iterations or available <= 0:
        return {
            "next_node": "diagnosis" if state["evidence"] else "escalation",
            "reason": "budget_exhausted",
        }
    decision = ctx.ask(Investigation, payload(state, ctx, "read"))
    evidence = list(state["evidence"])
    calls = 0
    for request in decision.calls[:available]:
        try:
            result = ctx.read(request.tool, request.arguments)
        except RunStopped as error:
            return {
                "tool_calls": state["tool_calls"] + calls, "evidence": evidence,
                "reason": str(error), "next_node": "escalation",
            }
        calls += 1
        if result:
            evidence.append(result)
    ctx.log("investigation", "An investigation iteration completed.", collected=len(evidence))
    return {
        "iterations": state["iterations"] + 1, "tool_calls": state["tool_calls"] + calls,
        "evidence": evidence,
        "next_node": "diagnosis" if decision.sufficient and evidence else "investigation",
    }


@bounded
def diagnosis(state: AgentState, runtime: AgentRuntime) -> AgentState:
    ctx = runtime.context
    ids = {item["id"] for item in state["evidence"]}

    def check(answer: Diagnosis) -> str | None:
        cited = {str(item) for item in answer.supporting_evidence_ids + answer.conflicting_evidence}
        if cited <= ids:
            return None
        return "Evidence IDs must be copied from the top-level id of the evidence items: " + ", ".join(sorted(ids))

    result = ctx.ask(Diagnosis, payload(state, ctx), check)
    diagnostic = Diagnostic(incident_id=state["incident_id"], **result.model_dump())
    ctx.log("diagnosis", "An evidence-linked diagnosis was recorded.", diagnostic=diagnostic.model_dump(mode="json"))
    return {"diagnosis": diagnostic.model_dump(mode="json"), "next_node": "planning"}


@bounded
def planning(state: AgentState, runtime: AgentRuntime) -> AgentState:
    ctx = runtime.context
    context = payload(state, ctx, "write")
    context["diagnostic"] = state["diagnosis"]
    supported = state["diagnosis"]["supporting_evidence_ids"]
    blocked: list[PolicyBlocked] = []
    plans: list[Plan] = []

    def check(answer: ProposedPlan) -> str | None:
        """Tell the model why policy rejected a plan. Policy still gates every retry."""
        blocked.clear()
        if not answer.actions or len(answer.actions) > context["available_tool_budget"]:
            return None
        try:
            if not all(str(item.evidence_id) in supported for item in answer.actions):
                raise PolicyBlocked("Plan evidence must support the diagnosis. Use one of: " + ", ".join(supported))
            plans.append(ctx.describe_plan(answer.actions, state["evidence"]))
        except PolicyBlocked as error:
            blocked.append(error)
            return f"{error} Return an empty action list if no safe repair exists."
        return None

    try:
        proposals = ctx.ask(ProposedPlan, context, check).actions
    except RunStopped as error:
        if str(error) == "invalid_model_output" and blocked:
            raise blocked[0] from error
        raise
    if not proposals:
        return {"plan": None, "reason": "insufficient_evidence", "next_node": "escalation"}
    if len(proposals) > context["available_tool_budget"]:
        return {"plan": None, "reason": "budget_exhausted", "next_node": "escalation"}
    plan = plans[-1]
    value = plan.model_dump(mode="json")
    ctx.log("planning", "A structured recovery plan was recorded.", plan=value)
    return {
        "plan": value, "diagnosis": {**state["diagnosis"], "recommended_recovery_plan": value},
        "next_node": "authorization",
    }


@bounded
def authorization(state: AgentState, runtime: AgentRuntime) -> AgentState:
    if runtime.context.authorize(Plan.model_validate(state["plan"])):
        return {"next_node": "execution"}
    return {"status": "awaiting_approval", "next_node": END}


@bounded
def execution(state: AgentState, runtime: AgentRuntime) -> AgentState:
    ctx = runtime.context
    plan = Plan.model_validate(state["plan"])
    calls = state["tool_calls"]
    for index, action in enumerate(plan.actions):
        if calls >= ctx.settings.recovery_max_tool_calls - 1:
            return {"tool_calls": calls, "reason": "budget_exhausted", "next_node": "escalation"}
        calls += 1
        try:
            ctx.execute(plan, action, state["environment"])
        except RunStopped as error:
            return {"tool_calls": calls, "reason": str(error), "next_node": "escalation"}
        except PolicyBlocked:
            ctx.log(
                "authorization", "A write was blocked during its final precondition check.",
                action_id=str(action.id), tool=action.tool, decision="blocked",
            )
            return {
                "tool_calls": calls, "reason": "policy_blocked",
                "next_node": "verification" if index else "escalation",
            }
        except Exception:
            ctx.log("tool", "A write tool did not complete.", action_id=str(action.id), tool=action.tool)
            return {
                "tool_calls": calls, "reason": "internal_error",
                "next_node": "verification" if index else "escalation",
            }
    return {"tool_calls": calls, "next_node": "verification"}


@bounded
def verification(state: AgentState, runtime: AgentRuntime) -> AgentState:
    ctx = runtime.context
    result = ctx.verify(Plan.model_validate(state["plan"]), state["environment"])
    history = [*state.get("verification", []), result.model_dump(mode="json")]
    if result.passed:
        return {"verification": history, "status": "recovered", "next_node": END}
    if (
        state["retries"] < ctx.settings.recovery_max_retries
        and state["iterations"] < ctx.settings.recovery_max_investigation_iterations
        and state["tool_calls"] < ctx.settings.recovery_max_tool_calls - 1
    ):
        return {
            "verification": history, "retries": state["retries"] + 1, "plan": None,
            "next_node": "investigation",
        }
    return {"verification": history, "reason": "verification_failed", "next_node": "escalation"}


def escalation(state: AgentState, runtime: AgentRuntime) -> AgentState:
    ctx = runtime.context
    if state["reason"] == "cancelled" or not ctx.escalate(state["reason"]):
        ctx.log("cancellation", "The recovery run was cancelled.")
        return {"status": "cancelled", "next_node": END}
    return {"status": "escalated", "tool_calls": state["tool_calls"] + 1, "next_node": END}


def route(state: AgentState) -> str:
    return state["next_node"]


graph = StateGraph(AgentState, context_schema=RecoveryContext)
nodes = (
    observation, investigation, diagnosis, planning, authorization, execution, verification, escalation,
)
for node in nodes:
    graph.add_node(node.__name__, node)

destinations = [node.__name__ for node in nodes] + [END]
graph.add_conditional_edges(START, route, destinations)
for node in nodes:
    graph.add_conditional_edges(node.__name__, route, destinations)
agent_graph = graph.compile()
