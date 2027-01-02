from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .simulation.rules import Invariant, default_invariants

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_prefix="GHOSTPROCESS_",
        extra="ignore",
        hide_input_in_errors=True,
    )

    database_url: str = "sqlite:///./ghostprocess.db"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    llm_provider: Literal["disabled", "openai"] = "disabled"
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None
    llm_base_url: str = "https://api.openai.com/v1"
    # Low effort keeps each step to a few seconds. Set to an empty value for models without reasoning.
    llm_reasoning_effort: Literal["", "minimal", "low", "medium", "high"] = "low"
    simulation_token: SecretStr | None = None
    require_llm: bool = False
    public_demo: bool = False
    demo_access_code: SecretStr | None = None
    demo_storage_dir: Path | None = None
    demo_session_ttl_seconds: int = Field(default=3600, ge=1, le=86_400)
    demo_max_sessions: int = Field(default=8, ge=1, le=50)
    demo_session_creations_per_minute: int = Field(default=6, ge=1, le=60)
    demo_requests_per_minute: int = Field(default=150, ge=1, le=1000)
    demo_mutations_per_session: int = Field(default=16, ge=1, le=100)
    demo_runs_per_session: int = Field(default=6, ge=1, le=50)
    demo_runs_per_hour: int = Field(default=30, ge=1, le=500)
    demo_streams_per_session: int = Field(default=2, ge=1, le=5)
    api_requests_per_minute: int = Field(default=1600, ge=1, le=10_000)
    api_peer_requests_per_minute: int = Field(default=800, ge=1, le=10_000)
    api_max_body_bytes: int = Field(default=16_384, ge=256, le=1_048_576)
    simulation_invariants: list[Invariant] = Field(default_factory=default_invariants)
    recovery_max_tool_calls: int = Field(default=16, ge=2, le=100)
    recovery_max_investigation_iterations: int = Field(default=5, ge=1, le=25)
    recovery_max_retries: int = Field(default=1, ge=0, le=5)
    recovery_timeout_seconds: float = Field(default=240, gt=0, le=600)
    recovery_auto_max_affected_records: int = Field(default=1, ge=0, le=5)

    @model_validator(mode="after")
    def validate_settings(self) -> "Settings":
        rule_ids = [rule.id for rule in self.simulation_invariants]
        if len(rule_ids) != len(set(rule_ids)):
            raise ValueError("Simulation invariant IDs must be unique.")
        if self.public_demo and "*" in self.cors_origins:
            raise ValueError("Public demo mode requires explicit CORS origins.")
        return self
