from fastapi.testclient import TestClient
import pytest
from sqlalchemy import text

from app.config import PROJECT_ROOT, Settings
from app.database import build_engine
from app.graph import agent_graph
from app.llm import build_llm_provider
from app.main import create_app


def test_health_contract():
    with TestClient(create_app(Settings(_env_file=None, database_url="sqlite:///:memory:"))) as client:
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


def test_environment_overrides_dotenv_and_controls_cors(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        'GHOSTPROCESS_CORS_ORIGINS=["http://file.example"]\n'
        "GHOSTPROCESS_DATABASE_URL=sqlite:///:memory:\n"
        "VITE_API_BASE_URL=http://localhost:8000\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("GHOSTPROCESS_DATABASE_URL", raising=False)
    monkeypatch.setenv("GHOSTPROCESS_CORS_ORIGINS", '["http://browser.example"]')
    settings = Settings(_env_file=env_file, llm_provider="disabled")
    assert settings.database_url == "sqlite:///:memory:"
    with TestClient(create_app(settings)) as client:
        allowed = client.get("/api/v1/health", headers={"Origin": "http://browser.example"})
        denied = client.get("/api/v1/health", headers={"Origin": "http://file.example"})
    assert allowed.headers["access-control-allow-origin"] == "http://browser.example"
    assert "access-control-allow-origin" not in denied.headers


def test_sqlalchemy_and_graph_foundations():
    settings = Settings(_env_file=None, database_url="sqlite:///:memory:", llm_provider="disabled")
    engine = build_engine(settings)
    try:
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT 1")) == 1
    finally:
        engine.dispose()
    relative_engine = build_engine(
        Settings(_env_file=None, database_url="sqlite:///./ghostprocess.db", llm_provider="disabled")
    )
    try:
        assert relative_engine.url.database == str(PROJECT_ROOT / "ghostprocess.db")
    finally:
        relative_engine.dispose()
    assert "investigation" in agent_graph.get_graph().nodes


def test_provider_configuration(monkeypatch):
    monkeypatch.setenv("GHOSTPROCESS_LLM_PROVIDER", "disabled")
    assert build_llm_provider(Settings(_env_file=None)) is None
    monkeypatch.setenv("GHOSTPROCESS_LLM_PROVIDER", "openai")
    monkeypatch.setenv("GHOSTPROCESS_LLM_MODEL", "example-model")
    monkeypatch.setenv("GHOSTPROCESS_LLM_BASE_URL", "https://llm.example/v1")
    monkeypatch.delenv("GHOSTPROCESS_LLM_API_KEY", raising=False)
    assert build_llm_provider(Settings(_env_file=None)) is None
    monkeypatch.setenv("GHOSTPROCESS_LLM_API_KEY", "test-key")
    provider = build_llm_provider(Settings(_env_file=None))
    assert provider is not None
    with provider.client as client:
        assert provider.model == "example-model"
        assert str(client.base_url) == "https://llm.example/v1/"
