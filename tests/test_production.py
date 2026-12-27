import json

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import OpenAI

from app import demo
from app.config import Settings
from app.llm import LLMProvider
from app.main import create_app
from app.recovery.contracts import Diagnosis, Investigation, ProposedPlan
from app.recovery.provider import OpenAIReasoner
from test_recovery import EvidenceReasoner, wait_for

ROOT = "/api/v1"
EDU = ROOT + "/environments/education"
RUNS = ROOT + "/recovery/runs"
DEMO = ROOT + "/demo/sessions"


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None, public_demo=True, require_llm=True, demo_storage_dir=tmp_path,
        database_url=f"sqlite:///{(tmp_path / 'platform.sqlite').as_posix()}",
        cors_origins=["https://frontend.example"], llm_provider="disabled",
        simulation_token="private-operator-token",
    )


def grant(client, access_code=""):
    response = client.post(DEMO, json={"access_code": access_code})
    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["runs_remaining"] >= 1
    return {"Authorization": "Bearer " + response.json()["token"]}


def inject(client, headers, workflow_id, fault="missing_record"):
    return client.post(EDU + "/failures", headers=headers, json={"workflow_id": workflow_id, "fault": fault})


def test_session_isolation_across_real_api_sdk_approval_and_download(settings):
    calls = []
    model = EvidenceReasoner()
    schemas = {schema.__name__: schema for schema in (Investigation, Diagnosis, ProposedPlan)}

    def upstream(request):
        assert request.headers["Authorization"] == "Bearer server-only-fixture"
        payload = json.loads(request.content)
        assert payload["model"] == "production-fixture"
        context = json.loads(payload["messages"][1]["content"])
        schema = schemas[context.pop("schema")["title"]]
        calls.append(schema.__name__)
        result = model.structured(schema, context, 30)
        return httpx.Response(200, json={
            "id": "completion-fixture", "created": 1, "model": "production-fixture",
            "object": "chat.completion", "choices": [
                {"index": 0, "message": {"role": "assistant", "content": json.dumps(result)}, "finish_reason": "stop"},
            ],
        })

    with OpenAI(
        api_key="server-only-fixture", base_url="https://inference.example/v1",
        http_client=httpx.Client(transport=httpx.MockTransport(upstream)),
    ) as sdk:
        reasoner = OpenAIReasoner(LLMProvider(sdk, "production-fixture"))
        with TestClient(create_app(settings, reasoner=reasoner)) as client:
            assert client.get(ROOT + "/ready").json() == {"status": "ready"}
            preflight = client.options(DEMO, headers={
                "Origin": "https://frontend.example", "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            })
            assert preflight.headers["access-control-allow-origin"] == "https://frontend.example"
            assert "access-control-allow-origin" not in client.get(
                ROOT + "/demo", headers={"Origin": "https://untrusted.example"},
            ).headers
            assert client.get(EDU + "/workflows").status_code == 401
            assert client.post(EDU + "/reset", headers={
                "Authorization": "Bearer private-operator-token",
            }).status_code == 401
            assert client.post(RUNS, json={"incident_id": "invalid"}).status_code == 401
            a, b = grant(client), grant(client)
            workflow = client.get(EDU + "/workflows", headers=a).json()[0]
            assert workflow["id"] == client.get(EDU + "/workflows", headers=b).json()[0]["id"]
            assert inject(client, a, workflow["id"]).status_code == 200
            assert client.get(EDU + "/incidents", headers=b).json() == []
            incident = next(
                row for row in client.get(EDU + "/incidents", headers=a).json()
                if row["rule_id"] == "matching_projection"
            )
            response = client.post(RUNS, headers=a, json={"incident_id": incident["id"]})
            assert response.status_code == 202
            run_id = response.json()["id"]
            assert client.get(f"{RUNS}/{run_id}", headers=b).status_code == 404
            assert client.get(f"{RUNS}/{run_id}/report", headers=b).status_code == 404

            held = wait_for(client, run_id, timeout=settings.recovery_timeout_seconds + 5, headers=a)
            assert held["status"] == "awaiting_approval", held
            assert client.get(EDU + "/workflows/" + workflow["id"], headers=a).json()["status"] == "stalled"
            approval = {"plan_id": held["plan"]["id"], "approved": True}
            assert client.post(f"{RUNS}/{run_id}/approval", headers=b, json=approval).status_code == 404
            assert client.post(EDU + "/reset", headers=b).status_code == 200
            assert client.post(f"{RUNS}/{run_id}/approval", headers=a, json=approval).status_code == 202
            recovered = wait_for(client, run_id, headers=a)
            assert recovered["status"] == "recovered" and recovered["verification"][-1]["passed"]
            report = client.get(f"{RUNS}/{run_id}/report", headers=a)
            assert report.headers["content-disposition"].startswith("attachment")
            assert "Attempt 1: passed" in report.text
            assert "server-only-fixture" not in report.text
            assert {"Investigation", "Diagnosis", "ProposedPlan"} <= set(calls)


def test_expiry_reclaims_slots_and_restarts_create_fresh_sessions(settings, monkeypatch):
    settings.demo_max_sessions = 1
    settings.demo_session_ttl_seconds = 10
    offset = 0
    wall = demo.monotonic
    monkeypatch.setattr(demo, "monotonic", lambda: wall() + offset)
    with TestClient(create_app(settings)) as client:
        assert client.get(ROOT + "/health").status_code == 200
        assert client.get(ROOT + "/ready").status_code == 503
        first = grant(client)
        assert client.post(DEMO, json={}).status_code == 429
        offset += 11
        assert client.get(EDU + "/workflows", headers=first).status_code == 401
        second = grant(client)
        assert client.get(EDU + "/workflows", headers=second).status_code == 200
    with TestClient(create_app(settings)) as client:
        assert client.get(DEMO + "/current", headers=second).status_code == 401
        assert len(client.get(EDU + "/workflows", headers=grant(client)).json()) == 2


def test_session_and_global_quotas_survive_reset(settings):
    settings.demo_mutations_per_session = 2
    settings.demo_runs_per_hour = 1
    settings.demo_runs_per_session = 2
    with TestClient(create_app(settings, reasoner=EvidenceReasoner())) as client:
        a, b = grant(client), grant(client)
        workflow = client.get(EDU + "/workflows", headers=a).json()[0]["id"]
        assert inject(client, a, workflow).status_code == 200
        assert client.post(EDU + "/reset", headers=a).status_code == 200
        assert inject(client, a, workflow).status_code == 429
        assert inject(client, b, workflow).status_code == 200
        assert client.get(DEMO + "/current", headers=a).json()["mutations_remaining"] == 0
        assert client.get(DEMO + "/current", headers=b).json()["mutations_remaining"] == 1
        invalid_incident = {"incident_id": "ca773bd7-c6fd-49e1-899d-dd0d0da03d6f"}
        assert client.post(RUNS, headers=a, json=invalid_incident).status_code == 404
        limited = client.post(RUNS, headers=b, json=invalid_incident)
        assert limited.status_code == 429 and int(limited.headers["Retry-After"]) > 0


def test_demo_invite_body_and_rate_limits(settings):
    from pydantic import SecretStr

    settings.demo_access_code = SecretStr("fixture-invite")
    settings.demo_requests_per_minute = 2
    settings.api_max_body_bytes = 256
    with TestClient(create_app(settings)) as client:
        assert client.get(ROOT + "/demo").json()["access_code_required"] is True
        assert client.post(DEMO, json={}).status_code == 403
        assert client.post(DEMO, content=b"x" * 257).status_code == 413
        auth = grant(client, "fixture-invite")
        for _ in range(2):
            assert client.get(EDU + "/workflows", headers=auth).status_code == 200
        limited = client.get(EDU + "/workflows", headers=auth)
        assert limited.status_code == 429 and "Retry-After" in limited.headers
        assert client.get(ROOT + "/health").status_code == 200


def test_closed_incidents_and_notes_are_private_to_demo_session(settings):
    with TestClient(create_app(settings, reasoner=EvidenceReasoner())) as client:
        a, b = grant(client), grant(client)
        workflow = client.get(EDU + "/workflows", headers=a).json()[0]["id"]
        assert inject(client, a, workflow).is_success
        incident = client.get(EDU + "/incidents", headers=a).json()[0]["id"]
        close = f"{EDU}/incidents/{incident}/close"
        assert client.post(close, json={"reason": "private note"}, headers=b).status_code == 404
        assert client.post(close, json={"reason": "private note"}, headers=a).is_success
        assert client.get(ROOT + "/environments/operator-actions", headers=b).json() == []
        assert client.post(f"{EDU}/workflows/{workflow}/reset", headers=b).is_success
        assert client.get(EDU + "/workflows/" + workflow, headers=a).json()["status"] == "stalled"
