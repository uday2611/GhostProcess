from datetime import UTC, datetime, timedelta
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import build_engine
from app.main import create_app
from app.simulation import engine
from app.simulation.models import Challenge, ChallengeFault, EvaluationFault
from app.simulation.rules import default_invariants

BASE = "/api/v1/environments"
AUTH = {"Authorization": "Bearer test-operator-token"}


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None, database_url=f"sqlite:///{(tmp_path / 'simulation.db').as_posix()}",
        simulation_token="test-operator-token", simulation_invariants=default_invariants(),
        llm_provider="disabled",
    )


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as client:
        yield client


def get_workflows(client, environment):
    response = client.get(f"{BASE}/{environment}/workflows")
    assert response.status_code == 200
    return response.json()


def inject(client, environment, workflow_id, fault, **options):
    return client.post(
        f"{BASE}/{environment}/failures", headers=AUTH,
        json={"workflow_id": workflow_id, "fault": fault, **options},
    )


def get_events(client, environment, workflow_id, **options):
    response = client.get(
        f"{BASE}/{environment}/events", params={"workflow_id": workflow_id, **options},
    )
    assert response.status_code == 200
    return response.json()


def get_incidents(client, environment):
    response = client.get(f"{BASE}/{environment}/incidents")
    assert response.status_code == 200
    return response.json()


def get_labels(settings):
    database = build_engine(settings)
    try:
        with Session(database) as session:
            return {
                row.workflow_id: (row.fault, row.step)
                for row in session.scalars(select(EvaluationFault))
            }
    finally:
        database.dispose()


def test_healthy_workflows_and_event_pagination(client):
    expected = {
        "education": ["payment_initiated", "payment_confirmed", "erp_updated",
                      "receipt_generated", "confirmation_sent"],
        "e-commerce": ["order_placed", "order_cancelled", "refund_initiated",
                       "refund_completed", "customer_notified"],
        "recruitment": ["application_submitted", "assessment_assigned", "assessment_completed",
                        "ats_updated", "candidate_notified"],
    }
    catalog = client.get(BASE).json()
    assert {env["id"]: [step["id"] for step in env["steps"]] for env in catalog} == expected
    for environment, steps in expected.items():
        assert not get_incidents(client, environment)
        workflows = get_workflows(client, environment)
        assert len(workflows) == 2
        for workflow in workflows:
            assert workflow["status"] == "complete"
            assert workflow["current_step"] == steps[-1]
            assert [record["step"] for record in workflow["records"]] == steps
            assert all(
                record["data"]["reference"] == workflow["subject"]["reference"]
                for record in workflow["records"]
            )
            events = get_events(client, environment, workflow["id"], limit=2)
            events += get_events(
                client, environment, workflow["id"], after=events[-1]["sequence"],
            )
            assert [event["step"] for event in events] == steps
            assert {event["outcome"] for event in events} == {"accepted"}


@pytest.mark.parametrize(("environment", "fault", "step", "rule", "outcomes", "record_status"), [
    ("education", "dropped_webhook", "erp_updated", "expected_progress", [], None),
    ("e-commerce", "stale_state", "refund_initiated", "matching_projection", ["accepted"], "pending"),
    ("recruitment", "missing_record", "assessment_completed", "matching_projection", ["accepted"], None),
    ("education", "duplicate_event", "erp_updated", "single_message_delivery", ["accepted", "ignored"], "complete"),
    ("recruitment", "service_outage", "assessment_completed", "service_accepts_delivery", ["unavailable"], None),
    ("e-commerce", "failed_notification", "customer_notified", "notification_delivered", ["failed"], "failed"),
    ("recruitment", "out_of_order", "assessment_completed", "causal_delivery", ["rejected"], None),
    ("education", "malformed_payload", "erp_updated", "valid_event_payload", ["rejected"], None),
])
def test_fault_behavior(
    client, settings, environment, fault, step, rule, outcomes, record_status, monkeypatch,
):
    baseline, unaffected = get_workflows(client, environment)
    workflow_id = baseline["id"]
    response = inject(client, environment, workflow_id, fault)
    assert response.status_code == 200, response.text
    assert response.json() == {"workflow_id": workflow_id}
    assert inject(client, environment, workflow_id, "stale_state").status_code == 409

    workflow = client.get(f"{BASE}/{environment}/workflows/{workflow_id}").json()
    assert workflow["status"] == ("complete" if fault == "duplicate_event" else "stalled")
    matching = [record["status"] for record in workflow["records"] if record["step"] == step]
    assert matching == ([record_status] if record_status else [])
    observe = get_events(client, environment, workflow_id)
    deliveries = [event for event in observe if event["step"] == step]
    assert [event["outcome"] for event in deliveries] == outcomes

    incidents = get_incidents(client, environment)
    assert {incident["workflow_id"] for incident in incidents} == {workflow_id}
    primary = next(incident for incident in incidents if incident["rule_id"] == rule)
    assert primary["step"] == step
    assert set(primary["event_sequences"]).issubset({event["sequence"] for event in observe})
    assert get_workflows(client, environment)[1] == unaffected
    assert get_labels(settings) == {workflow_id: (fault, step)}
    public_data = json.dumps([workflow, observe, incidents, client.get("/openapi.json").json()])
    assert json.dumps(fault) not in public_data
    assert "EvaluationFault" not in public_data

    if fault == "duplicate_event":
        assert len({event["message_id"] for event in deliveries}) == 1
    if fault == "out_of_order":
        assert [event["step"] for event in observe] == [
            "application_submitted", "assessment_completed", "assessment_assigned",
        ]
    if fault == "malformed_payload":
        assert "reference" not in deliveries[0]["payload"]
    if fault == "service_outage":
        assert observe[1]["step"] == "assessment_assigned"
        assert observe[1]["outcome"] == "accepted"
        health_path = f"{BASE}/{environment}/services/health"
        services = {service["service"]: service for service in client.get(health_path).json()}
        assert services["assessment_platform"]["status"] == "unavailable"
        assert services["assessment_platform"]["unavailable_until"]
        monkeypatch.setattr(engine, "now", lambda: (datetime.now(UTC) + timedelta(hours=1)).isoformat())
        assert all(service["status"] == "healthy" for service in client.get(health_path).json())
        assert get_incidents(client, environment) == incidents


def test_persistence_and_scoped_reset(settings):
    with TestClient(create_app(settings)) as client:
        first = get_workflows(client, "education")[0]
        second = get_workflows(client, "recruitment")[0]
        assert inject(client, "education", first["id"], "service_outage", outage_seconds=120).is_success
        assert inject(client, "recruitment", second["id"], "duplicate_event").is_success
        observations = get_events(client, "education", first["id"])
        incidents = get_incidents(client, "education")
        labels = get_labels(settings)

    with TestClient(create_app(settings)) as client:
        assert get_events(client, "education", first["id"]) == observations
        assert get_incidents(client, "education") == incidents
        assert get_labels(settings) == labels
        assert get_workflows(client, "education")[0]["status"] == "stalled"
        response = client.post(f"{BASE}/education/reset", headers=AUTH)
        assert response.json() == {"environment": "education", "workflow_count": 2}
        assert not get_incidents(client, "education")
        restored = get_workflows(client, "education")[0]
        assert (restored["id"], restored["status"]) == (first["id"], "complete")
        assert all(
            event["sequence"] > observations[-1]["sequence"]
            for event in get_events(client, "education", first["id"])
        )
        assert all(
            row["status"] == "healthy"
            for row in client.get(f"{BASE}/education/services/health").json()
        )
        assert get_incidents(client, "recruitment")
        assert get_labels(settings) == {second["id"]: labels[second["id"]]}
        assert inject(client, "education", first["id"], "missing_record").is_success


def test_controls_require_authorization_and_validate_targets(client, settings):
    education = get_workflows(client, "education")[0]
    request = {"workflow_id": education["id"], "fault": "unknown"}
    assert client.post(f"{BASE}/education/failures", json=request).status_code == 401
    assert client.post(f"{BASE}/education/reset", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.post(f"{BASE}/education/failures", json=request, headers=AUTH).status_code == 422
    assert inject(client, "recruitment", education["id"], "malformed_payload").status_code == 404
    assert inject(
        client, "education", education["id"], "out_of_order", step="payment_initiated",
    ).status_code == 422
    assert get_labels(settings) == {}
    assert get_workflows(client, "education")[0] == education
    spec = client.get("/openapi.json").json()
    assert not any(path.endswith("/failures") for path in spec["paths"])


def test_detection_error_rolls_back_scenario(client, settings, monkeypatch):
    before = get_workflows(client, "education")[0]
    observations = get_events(client, "education", before["id"])
    real_detect = engine.detect

    def fail_after_detection(*args):
        real_detect(*args)
        raise RuntimeError("simulated detection failure")

    with monkeypatch.context() as patch:
        patch.setattr(engine, "detect", fail_after_detection)
        with pytest.raises(RuntimeError, match="simulated detection failure"):
            inject(client, "education", before["id"], "service_outage")

    assert get_workflows(client, "education")[0] == before
    assert get_events(client, "education", before["id"]) == observations
    assert not get_incidents(client, "education")
    assert get_labels(settings) == {}
    assert inject(client, "education", before["id"], "stale_state", step="receipt_generated").is_success
    assert get_labels(settings) == {before["id"]: ("stale_state", "receipt_generated")}


def test_invariant_configuration_is_scoped(settings, monkeypatch):
    monkeypatch.setenv("GHOSTPROCESS_SIMULATION_INVARIANTS", json.dumps([{
        "id": "education_projection", "check": "projection", "environment": "education",
        "step": "erp_updated", "severity": "low",
    }]))
    configured = Settings(
        _env_file=None, database_url=settings.database_url, simulation_token=settings.simulation_token,
        llm_provider="disabled",
    )
    with TestClient(create_app(configured)) as client:
        for environment in ("education", "recruitment"):
            workflow = get_workflows(client, environment)[0]
            assert inject(client, environment, workflow["id"], "stale_state").is_success
        incidents = get_incidents(client, "education")
        assert [(row["rule_id"], row["severity"]) for row in incidents] == [
            ("education_projection", "low"),
        ]
        assert not get_incidents(client, "recruitment")


def test_seeded_challenge_is_blind_reproducible_and_compound(client, settings):
    path = f"{BASE}/education"
    assert client.post(path + "/challenges", json={"seed": 42}).status_code == 401

    def create(seed=None):
        response = client.post(path + "/challenges", headers=AUTH, json={} if seed is None else {"seed": seed})
        assert response.status_code == 201, response.text
        challenge = response.json()
        assert set(challenge) == {"id", "environment", "workflow_ids"}
        assert client.get(path + "/challenges/" + challenge["id"], headers=AUTH).json() == challenge
        database = build_engine(settings)
        try:
            with Session(database) as session:
                assert session.get(Challenge, challenge["id"]).seed >= 0
                labels = list(session.scalars(select(ChallengeFault).where(
                    ChallengeFault.challenge_id == challenge["id"],
                )))
                return challenge, [(row.workflow_id, row.step, row.fault) for row in labels]
        finally:
            database.dispose()

    first, expected = create(42)
    assert len(expected) == 3
    grouped = [row for row in expected if row[0] == first["workflow_ids"][0]]
    assert len(grouped) == 2
    incidents = get_incidents(client, "education")
    assert {incident["workflow_id"] for incident in incidents} == set(first["workflow_ids"])
    assert len({row["rule_id"] for row in incidents if row["workflow_id"] == first["workflow_ids"][0]}) >= 2
    events = get_events(client, "education", first["workflow_ids"][0])
    assert any(event["outcome"] == "ignored" for event in events)
    assert client.post(path + "/challenges", headers=AUTH, json={"seed": 42}).status_code == 409
    assert inject(client, "education", first["workflow_ids"][0], "malformed_payload").status_code == 409
    assert client.post(path + "/reset", headers=AUTH).status_code == 200
    assert client.get(path + "/challenges/" + first["id"], headers=AUTH).status_code == 404
    assert create(42)[1] == expected
    assert client.post(path + "/reset", headers=AUTH).status_code == 200
    assert create(71)[1] != expected
    assert client.post(path + "/reset", headers=AUTH).status_code == 200
    assert len(create()[1]) == 3


def test_single_reset_is_scoped_and_allows_reinjection(client):
    first, second = get_workflows(client, "education")
    a, b = first["id"], second["id"]
    assert inject(client, "education", b, "malformed_payload").is_success
    assert inject(client, "education", a, "service_outage").is_success
    prefix = BASE + "/education/workflows/"
    untouched = get_events(client, "education", b)
    assert client.post(prefix + b + "/reset", headers=AUTH).status_code == 409
    assert client.post(prefix + a + "/reset", headers=AUTH).is_success
    assert get_events(client, "education", b) == untouched
    assert {i["workflow_id"] for i in get_incidents(client, "education")} == {b}
    assert inject(client, "education", a, "failed_notification").is_success


def test_reset_challenge_member_preserves_other_workflow(client):
    path = BASE + "/education"
    challenge = client.post(path + "/challenges", headers=AUTH, json={"seed": 42}).json()
    first, second = challenge["workflow_ids"]
    before = get_events(client, "education", first)
    assert client.post(f"{path}/workflows/{second}/reset", headers=AUTH).is_success
    assert get_events(client, "education", first) == before
    remaining = client.get(path + "/challenges/" + challenge["id"], headers=AUTH).json()
    assert remaining["workflow_ids"] == [first]
    assert client.post(f"{path}/workflows/{first}/reset", headers=AUTH).is_success
    assert client.post(path + "/challenges", headers=AUTH, json={"seed": 23}).is_success
