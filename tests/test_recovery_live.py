from os import getenv
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.mark.skipif(
    getenv("GHOSTPROCESS_RUN_LIVE_SMOKE") != "1", reason="Opt in to a live configured LLM call.",
)
def test_live_llm_recovers_failed_simulated_notification(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'live-smoke.db').as_posix()}",
        simulation_token="live-smoke-operator", recovery_timeout_seconds=150,
    )
    assert settings.llm_provider == "openai", "Configure the LLM provider, model and key before opting in."
    headers = {"Authorization": "Bearer live-smoke-operator"}
    prefix = "/api/v1/environments/recruitment"
    with TestClient(create_app(settings)) as client:
        workflow = client.get(f"{prefix}/workflows").json()[0]
        injected = client.post(f"{prefix}/failures", headers=headers, json={
            "workflow_id": workflow["id"], "fault": "failed_notification",
        })
        assert injected.status_code == 200
        incident = next(row for row in client.get(f"{prefix}/incidents").json()
                        if row["rule_id"] == "notification_delivered")
        started = client.post("/api/v1/recovery/runs", headers=headers, json={"incident_id": incident["id"]})
        assert started.status_code == 202
        run_id = started.json()["id"]
        deadline = monotonic() + 155
        while monotonic() < deadline:
            report = client.get(f"/api/v1/recovery/runs/{run_id}", headers=headers).json()
            if report["status"] not in ("queued", "running"):
                break
            sleep(0.5)
        assert report["status"] == "recovered", report
        assert report["evidence"] and report["diagnostic"]["supporting_evidence_ids"]
        assert report["verification"][-1]["passed"]
