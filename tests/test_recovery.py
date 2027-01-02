from dataclasses import replace
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import build_engine
from app.main import create_app
from app.recovery.contracts import Diagnosis, Investigation, ProposedPlan
from app.recovery.models import Activity, AppliedAction, Approval, EscalationTicket
from app.recovery.tools import ChangeResult
from app.simulation.models import EvaluationFault

BASE = "/api/v1/environments"
RUNS = "/api/v1/recovery/runs"
AUTH = {"Authorization": "Bearer recovery-test"}
TERMINAL = {"awaiting_approval", "recovered", "escalated", "cancelled"}


class EvidenceReasoner:
    def __init__(self):
        self.requests = []

    def structured(self, schema, context, timeout):
        self.requests.append((schema, context))
        step = context["incident"]["step"]
        evidence = context["evidence"]
        event_evidence = next((item for item in evidence if item["result"].get("events")), None)
        if schema is Investigation:
            if not evidence:
                tool = {
                    "education": "get_transaction_details", "e-commerce": "get_order_details",
                    "recruitment": "get_assessment_details",
                }[context["incident"]["environment"]]
                return {"calls": [{"tool": tool}], "sufficient": False}
            failure = any(
                row["step"] == step and row["status"] == "failed"
                for row in evidence[0]["result"]["records"]
            )
            tool = "inspect_failed_events" if failure else "query_event_history"
            return {"calls": [{"tool": tool, "arguments": {"step": step}}], "sufficient": True}
        if schema is Diagnosis:
            return {
                "symptoms": ["The expected final projection is incomplete."],
                "root_cause_hypothesis": "A service delivery did not produce the expected projection.",
                "supporting_evidence_ids": [item["id"] for item in evidence],
                "conflicting_evidence": [], "confidence": 0.91, "missing_information": [],
            }
        assert schema is ProposedPlan
        if event_evidence is None:
            return {"actions": []}
        event = event_evidence["result"]["events"][-1]
        tool = {
            "accepted": "synchronize_nonfinancial_record", "failed": "retry_failed_notification",
            "rejected": "replay_verified_event", "unavailable": "replay_verified_event",
        }[event["outcome"]]
        return {"actions": [{
            "tool": tool, "event_sequence": event["sequence"], "evidence_id": event_evidence["id"],
        }]}


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None, database_url=f"sqlite:///{(tmp_path / 'recovery.db').as_posix()}",
        simulation_token="recovery-test", llm_provider="disabled",
    )


def inject(client, environment, fault, rule, **kwargs):
    prefix = f"{BASE}/{environment}"
    workflow = client.get(f"{prefix}/workflows").json()[0]
    response = client.post(
        f"{prefix}/failures", headers=AUTH,
        json={"workflow_id": workflow["id"], "fault": fault, **kwargs},
    )
    assert response.status_code == 200, response.text
    incident = next(item for item in client.get(f"{prefix}/incidents").json() if item["rule_id"] == rule)
    return workflow["id"], incident["id"]


def start(client, incident):
    response = client.post(RUNS, headers=AUTH, json={"incident_id": incident})
    assert response.status_code == 202, response.text
    return response.json()["id"]


def wait_for(client, run_id, timeout=10, headers=None):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        response = client.get(f"{RUNS}/{run_id}", headers=AUTH if headers is None else headers)
        assert response.status_code == 200, response.text
        run = response.json()
        if run["status"] in TERMINAL:
            return run
        sleep(0.04)
    pytest.fail(f"Recovery did not finish: {run}")


def test_dynamic_investigation_repairs_notification_and_streams_sanitized_activity(settings):
    reasoner = EvidenceReasoner()
    with TestClient(create_app(settings, reasoner=reasoner)) as client:
        workflow, incident = inject(client, "e-commerce", "failed_notification", "notification_delivered")
        run_id = start(client, incident)
        report = wait_for(client, run_id)
        assert report["status"] == "recovered", report
        assert [item["tool"] for item in report["evidence"]] == ["get_order_details", "inspect_failed_events"]
        assert report["diagnostic"]["incident_id"] == incident
        assert report["diagnostic"]["supporting_evidence_ids"] == [item["id"] for item in report["evidence"]]
        assert report["diagnostic"]["recommended_recovery_plan"] == report["plan"]
        action = report["plan"]["actions"][0]
        assert action["required_approval"] == "automatic"
        assert report["verification"][-1]["verified_actions"] == [action["id"]]
        assert report["verification"][-1]["passed"]
        prefix = f"{BASE}/e-commerce"
        assert client.get(f"{prefix}/workflows/{workflow}").json()["status"] == "complete"
        assert client.get(f"{prefix}/incidents").json() == []
        events = client.get(f"{prefix}/events", params={"workflow_id": workflow}).json()
        assert [event["outcome"] for event in events if event["step"] == "customer_notified"] == [
            "failed", "accepted",
        ]
        stream = client.get(f"{RUNS}/{run_id}/activity", headers=AUTH)
        assert stream.headers["content-type"].startswith("text/event-stream")
        assert "Independent verification confirmed recovery." in stream.text
        assert '"phase": "investigation"' in stream.text
        assert '"tool": "inspect_failed_events"' in stream.text
        assert "A service delivery did not produce" not in stream.text
        assert '"failed_notification"' not in stream.text
        first_id = stream.text.split("id: ", 1)[1].splitlines()[0]
        resumed = client.get(f"{RUNS}/{run_id}/activity", headers={**AUTH, "Last-Event-ID": first_id})
        assert f"id: {first_id}\n" not in resumed.text
        assert client.get(RUNS, headers=AUTH).json()[0]["verified"] is True
        assert client.get(f"{RUNS}/audit", headers=AUTH).json()[0]["tool"] == "retry_failed_notification"
        analytics = client.get(f"{RUNS}/analytics", headers=AUTH).json()
        assert analytics["verified_recoveries"] == 1 and analytics["patterns"][0]["verified_runs"] == 1
        resolved = client.get(f"{prefix}/incidents", params={"status": "all"}).json()
        assert {item["status"] for item in resolved} == {"resolved"}
        timeline = client.get(f"{RUNS}/{run_id}/timeline", headers=AUTH).json()
        assert [entry["id"] for entry in timeline] == sorted(entry["id"] for entry in timeline)
        assert client.get(f"{RUNS}/{run_id}/timeline", headers=AUTH, params={
            "after": timeline[0]["id"],
        }).json() == timeline[1:]
        report_download = client.get(f"{RUNS}/{run_id}/report", headers=AUTH)
        assert report_download.headers["content-disposition"].startswith("attachment")
        assert all(title in report_download.text for title in (
            "INCIDENT DETAILS", "TIMELINE", "EVIDENCE", "ROOT-CAUSE HYPOTHESIS",
            "RECOVERY ACTIONS", "VERIFICATION RESULTS", "REMAINING LIMITATIONS",
        ))
        assert f"Executed {action['tool']}" in report_download.text
        assert client.get(f"{RUNS}/{run_id}/report").status_code == 401
    assert len([schema for schema, _ in reasoner.requests if schema is Investigation]) == 2
    for _, context in reasoner.requests:
        assert "@example.invalid" not in str(context)
        assert "'failed_notification'" not in str(context)
        assert "'fault':" not in str(context)
        assert "recovery-test" not in str(context)


def test_verified_memory_matches_new_case_after_fixture_reset(settings):
    class MemoryReasoner(EvidenceReasoner):
        def structured(self, schema, context, timeout):
            result = super().structured(schema, context, timeout)
            if schema is Investigation and not context["evidence"]:
                result["calls"].append({"tool": "search_recovery_memory"})
            return result

    with TestClient(create_app(settings, reasoner=MemoryReasoner())) as client:
        _, incident = inject(client, "recruitment", "failed_notification", "notification_delivered")
        first = start(client, incident)
        assert wait_for(client, first)["status"] == "recovered"
        memory = client.get(f"{RUNS}/memory", headers=AUTH).json()
        assert [item["run_id"] for item in memory] == [first]
        assert memory[0]["evidence_patterns"] == ["candidate_notified:failed"]

        assert client.post(f"{BASE}/recruitment/reset", headers=AUTH).is_success
        _, new_incident = inject(client, "recruitment", "failed_notification", "notification_delivered")
        second = wait_for(client, start(client, new_incident))
        assert second["status"] == "recovered", second
        historical = next(item for item in second["evidence"] if item["tool"] == "search_recovery_memory")
        assert historical["result"]["recoveries"] == memory
        assert second["plan"]["actions"][0]["evidence_id"] != historical["id"]
        report = client.get(f"{RUNS}/{first}/report", headers=AUTH)
        assert incident in report.text and "candidate_notified" in report.text


def test_sensitive_plan_is_persisted_and_requires_exact_approval(settings):
    with TestClient(create_app(settings, reasoner=EvidenceReasoner())) as client:
        workflow, incident = inject(client, "education", "missing_record", "matching_projection")
        run_id = start(client, incident)
        report = wait_for(client, run_id)
        assert report["status"] == "awaiting_approval", report
        plan = report["plan"]
        assert plan["actions"][0]["risk"] == "sensitive"
        assert client.get(f"{BASE}/education/workflows/{workflow}").json()["status"] == "stalled"
        assert client.post(
            f"{RUNS}/{run_id}/approval", headers=AUTH, json={"plan_id": str(uuid4()), "approved": True},
        ).status_code == 409
    with TestClient(create_app(settings, reasoner=EvidenceReasoner())) as client:
        assert client.post(
            f"{RUNS}/{run_id}/approval", json={"plan_id": plan["id"], "approved": True},
        ).status_code == 401
        assert client.post(
            f"{RUNS}/{run_id}/approval", headers=AUTH, json={"plan_id": plan["id"], "approved": True},
        ).status_code == 202
        run = wait_for(client, run_id)
        assert run["status"] == "recovered", run
        assert client.get(f"{BASE}/education/workflows/{workflow}").json()["status"] == "complete"
    database = build_engine(settings)
    try:
        with Session(database) as session:
            approved = session.scalar(select(Approval))
            assert approved.approved and approved.idempotency_key == plan["actions"][0]["idempotency_key"]
            assert session.get(AppliedAction, approved.idempotency_key).run_id == run_id
            assert session.get(EvaluationFault, workflow).fault == "missing_record"
    finally:
        database.dispose()


def test_financial_repair_is_blocked_even_with_valid_evidence(settings):
    with TestClient(create_app(settings, reasoner=EvidenceReasoner())) as client:
        workflow, incident = inject(client, "e-commerce", "missing_record", "matching_projection")
        run_id = start(client, incident)
        assert wait_for(client, run_id)["status"] == "escalated"
        assert client.get(f"{BASE}/e-commerce/workflows/{workflow}").json()["status"] == "stalled"
    database = build_engine(settings)
    try:
        with Session(database) as session:
            assert session.scalar(select(EscalationTicket.reason)) == "policy_blocked"
            assert session.scalar(select(AppliedAction)) is None
    finally:
        database.dispose()


def test_reset_invalidates_pending_approval_source(settings):
    with TestClient(create_app(settings, reasoner=EvidenceReasoner())) as client:
        workflow, incident = inject(client, "education", "missing_record", "matching_projection")
        run_id = start(client, incident)
        plan = wait_for(client, run_id)["plan"]
        assert client.post(f"{BASE}/education/reset", headers=AUTH).is_success
        assert client.post(
            f"{RUNS}/{run_id}/approval", headers=AUTH, json={"plan_id": plan["id"], "approved": True},
        ).status_code == 202
        assert wait_for(client, run_id)["status"] == "escalated"
        assert client.get(f"{BASE}/education/workflows/{workflow}").json()["status"] == "complete"
    database = build_engine(settings)
    try:
        with Session(database) as session:
            assert session.scalar(select(AppliedAction)) is None
    finally:
        database.dispose()


@pytest.mark.parametrize("threshold", [1, 2])
def test_verified_replay_preserves_prior_delivery_and_recovers_workflow(settings, threshold):
    settings.recovery_auto_max_affected_records = threshold
    with TestClient(create_app(settings, reasoner=EvidenceReasoner())) as client:
        workflow, incident = inject(
            client, "education", "out_of_order", "causal_delivery", step="receipt_generated",
        )
        path = f"{BASE}/education/workflows/{workflow}"
        before = client.get(path).json()
        original_events = client.get(f"{BASE}/education/events", params={"workflow_id": workflow}).json()
        run_id = start(client, incident)
        report = wait_for(client, run_id)
        if threshold == 1:
            assert report["status"] == "awaiting_approval", report
            assert client.get(path).json() == before
            assert client.get(f"{BASE}/education/events", params={"workflow_id": workflow}).json() == original_events
            action = report["plan"]["actions"][0]
            assert action["risk"] == "low"
            assert action["required_approval"] == "human"
            assert action["preview"]["approval_reasons"] == ["blast_radius"]
            assert action["preview"]["affected_records"] == 2
            assert [row["status"] for row in action["preview"]["current_records"]] == ["missing", "missing"]
            assert [row["step"] for row in action["preview"]["proposed_records"]] == [
                "receipt_generated", "confirmation_sent",
            ]
            assert any(row["predicted"] == "satisfied" for row in action["preview"]["invariants"])
            assert client.post(f"{RUNS}/{run_id}/approval", headers=AUTH, json={
                "plan_id": report["plan"]["id"], "approved": True,
            }).status_code == 202
            report = wait_for(client, run_id)
        assert report["status"] == "recovered", report
        assert report["plan"]["actions"][0]["tool"] == "replay_verified_event"
        events = client.get(f"{BASE}/education/events", params={"workflow_id": workflow}).json()
        assert [event["outcome"] for event in events if event["step"] == "receipt_generated"] == [
            "rejected", "accepted",
        ]


def test_changed_projection_invalidates_an_approved_preview(settings):
    with TestClient(create_app(settings, reasoner=EvidenceReasoner())) as client:
        workflow, incident = inject(client, "education", "missing_record", "matching_projection")
        run_id = start(client, incident)
        report = wait_for(client, run_id)
        assert report["status"] == "awaiting_approval"
        database = build_engine(settings)
        try:
            with Session(database) as session, session.begin():
                from app.simulation.models import Record

                prerequisite = session.get(Record, (workflow, "payment_confirmed"))
                prerequisite.data = {**prerequisite.data, "amount_minor": 1}
        finally:
            database.dispose()
        assert client.post(f"{RUNS}/{run_id}/approval", headers=AUTH, json={
            "plan_id": report["plan"]["id"], "approved": True,
        }).status_code == 202
        assert wait_for(client, run_id)["status"] == "escalated"
        current = client.get(f"{BASE}/education/workflows/{workflow}").json()
        assert not any(row["step"] == "erp_updated" for row in current["records"])


@pytest.mark.parametrize("failure", ["malformed_payload", "dropped_webhook"])
def test_unverified_source_escalates(settings, failure):
    with TestClient(create_app(settings, reasoner=EvidenceReasoner())) as client:
        workflow, incident = inject(client, "recruitment", failure, "expected_progress")
        run_id = start(client, incident)
        assert wait_for(client, run_id)["status"] == "escalated"
        assert client.get(f"{BASE}/recruitment/workflows/{workflow}").json()["status"] == "stalled"


def test_verification_queries_do_not_trust_an_executor_success_claim(settings):
    reasoner = EvidenceReasoner()
    app = create_app(settings, reasoner=reasoner)
    with TestClient(app) as client:
        registry = app.state.recovery.registry
        name = "retry_failed_notification"
        registry.tools[name] = replace(
            registry.tools[name],
            handler=lambda scope, args: ChangeResult(updated_steps=["candidate_notified"]),
        )
        workflow, incident = inject(client, "recruitment", "failed_notification", "notification_delivered")
        report = wait_for(client, start(client, incident))
        assert report["status"] == "escalated", report
        assert len(report["verification"]) == 2
        assert all(not attempt["passed"] for attempt in report["verification"])
        assert len([schema for schema, _ in reasoner.requests if schema is Investigation]) == 3
        assert client.get(f"{BASE}/recruitment/workflows/{workflow}").json()["status"] == "stalled"


@pytest.mark.parametrize("cancel", [True, False])
def test_cancellation_and_timeout_stop_pending_model_calls(settings, cancel):
    entered = Event()
    release = Event()

    class SlowReasoner:
        def structured(self, schema, context, timeout):
            entered.set()
            release.wait(5)
            return {"calls": [], "sufficient": False}

    settings.recovery_timeout_seconds = 4 if cancel else 1.5
    try:
        with TestClient(create_app(settings, reasoner=SlowReasoner())) as client:
            _, incident = inject(client, "education", "failed_notification", "notification_delivered")
            run_id = start(client, incident)
            assert entered.wait(3)
            if cancel:
                assert client.post(f"{RUNS}/{run_id}/cancel", headers=AUTH).status_code == 202
            assert wait_for(client, run_id)["status"] == ("cancelled" if cancel else "escalated")
    finally:
        release.set()
    database = build_engine(settings)
    try:
        with Session(database) as session:
            assert session.scalar(select(AppliedAction)) is None
            assert session.scalar(select(EscalationTicket.reason)) == (None if cancel else "timeout")
    finally:
        database.dispose()


def test_unavailable_write_tool_cannot_run_as_an_investigative_read(settings):
    class UnsupportedReasoner:
        def structured(self, schema, context, timeout):
            assert schema is Investigation
            return {"calls": [{"tool": "retry_failed_notification", "arguments": {"event_sequence": 1}}],
                    "sufficient": True}

    settings.recovery_max_investigation_iterations = 1
    with TestClient(create_app(settings, reasoner=UnsupportedReasoner())) as client:
        _, incident = inject(client, "education", "failed_notification", "notification_delivered")
        report = wait_for(client, start(client, incident))
        assert report["status"] == "escalated"
        assert report["evidence"] == []
    database = build_engine(settings)
    try:
        with Session(database) as session:
            assert session.scalar(select(Activity.summary).where(Activity.kind == "tool")) == "A read tool request was rejected."
            assert session.scalar(select(AppliedAction)) is None
    finally:
        database.dispose()


def test_close_with_reason_and_reset_preserve_escalation(settings):
    with TestClient(create_app(settings, reasoner=EvidenceReasoner())) as client:
        workflow, incident = inject(client, "education", "malformed_payload", "valid_event_payload")
        run = start(client, incident)
        assert wait_for(client, run)["status"] == "escalated"
        prefix = BASE + "/education"
        close = f"{prefix}/incidents/{incident}/close"
        reset = f"{prefix}/workflows/{workflow}/reset"
        note = {"reason": "  Cannot verify the business reference  "}
        assert client.post(close, json=note).status_code == 401
        assert client.post(reset).status_code == 401
        assert client.get(BASE + "/operator-actions").status_code == 401
        assert client.post(close.replace("education", "recruitment"), headers=AUTH, json=note).status_code == 404
        for invalid in ({}, {"reason": "  "}, {"reason": "x" * 501}):
            assert client.post(close, headers=AUTH, json=invalid).status_code == 422
        before = client.get(prefix + "/incidents").json()
        result = client.post(close, headers=AUTH, json=note)
        assert result.status_code == 200 and result.json()["reason"] == note["reason"].strip()
        assert client.post(close, headers=AUTH, json=note).status_code == 409
        assert client.post(RUNS, headers=AUTH, json={"incident_id": incident}).status_code == 409
        assert client.get(prefix + "/incidents").json() == [i for i in before if i["id"] != incident]
        all_rows = client.get(prefix + "/incidents?status=all")
        assert next(i for i in all_rows.json() if i["id"] == incident)["status"] == "closed"
        assert "Cannot verify" not in all_rows.text
        assert client.get(f"{prefix}/workflows/{workflow}").json()["status"] == "stalled"
        assert client.post(reset, headers=AUTH, json={"incident_id": incident}).status_code == 200
        assert client.post(reset, headers=AUTH, json={"incident_id": incident}).status_code == 409
        assert client.get(f"{prefix}/workflows/{workflow}").json()["status"] == "complete"
    with TestClient(create_app(settings, reasoner=EvidenceReasoner())) as client:
        history = client.get(BASE + "/operator-actions", headers=AUTH).json()
        assert [item["action"] for item in history] == ["workflow_reset", "incident_closed"]
        assert history[-1]["incident_id"] == incident
        assert note["reason"].strip() in client.get(f"{RUNS}/{run}/report", headers=AUTH).text
        stats = client.get(RUNS + "/analytics", headers=AUTH).json()
        assert stats["verified_recoveries"] == 0 and stats["escalated_runs"] == 1


def test_operator_controls_blocked_during_approval(settings):
    with TestClient(create_app(settings, reasoner=EvidenceReasoner())) as client:
        workflow, incident = inject(client, "education", "missing_record", "matching_projection")
        assert wait_for(client, start(client, incident))["status"] == "awaiting_approval"
        prefix = BASE + "/education"
        assert client.post(f"{prefix}/incidents/{incident}/close", headers=AUTH, json={"reason": "Test"}).status_code == 409
        assert client.post(f"{prefix}/workflows/{workflow}/reset", headers=AUTH).status_code == 409
        assert not client.get(BASE + "/operator-actions", headers=AUTH).json()


@pytest.mark.parametrize("bad_answers, status, reason", [(1, "recovered", None), (99, "escalated", "invalid_model_output")])
@pytest.mark.parametrize("fault", ["malformed", "unknown_evidence"])
def test_invalid_diagnosis_is_corrected_or_escalated(settings, fault, bad_answers, status, reason):
    class Flawed(EvidenceReasoner):
        attempts = 0
        corrections = []

        def structured(self, schema, context, timeout):
            result = super().structured(schema, context, timeout)
            if schema is not Diagnosis:
                return result
            self.attempts += 1
            self.corrections = [*self.corrections, context.get("correction")]
            if self.attempts > bad_answers:
                return result
            if fault == "malformed":
                return Diagnosis.model_validate_json("{}")
            return {**result, "supporting_evidence_ids": [str(uuid4())]}

    reasoner = Flawed()
    with TestClient(create_app(settings, reasoner=reasoner)) as client:
        _, incident = inject(client, "e-commerce", "failed_notification", "notification_delivered")
        run = wait_for(client, start(client, incident))
    assert (run["status"], run["failure_reason"]) == (status, reason)
    assert reasoner.attempts == (2 if bad_answers == 1 else 3)
    assert reasoner.corrections[0] is None and reasoner.corrections[1]["problems"]


def test_provider_accepts_fenced_json():
    from types import SimpleNamespace as NS
    from app.recovery.contracts import Investigation
    from app.recovery.provider import OpenAIReasoner

    reply = NS(choices=[NS(message=NS(content='```json\n{"calls": [], "sufficient": true}\n```'))])
    client = NS(chat=NS(completions=NS(create=lambda **_: reply)))
    client.with_options = lambda **_: client
    assert OpenAIReasoner(NS(client=client, model="fixture")).structured(Investigation, {}, 1).sufficient
