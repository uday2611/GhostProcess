from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .catalog import ENVIRONMENTS
from .contracts import EnvironmentId, Severity

Check = Literal[
    "progress", "projection", "unique_message", "payload", "order", "availability",
    "notification",
]


class Invariant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    check: Check
    environment: EnvironmentId | None = None
    step: str | None = None
    severity: Severity = "medium"
    enabled: bool = True

    @model_validator(mode="after")
    def validate_step(self) -> "Invariant":
        if self.step:
            environments = (
                [ENVIRONMENTS[self.environment]] if self.environment else ENVIRONMENTS.values()
            )
            if not any(self.step == step.id for env in environments for step in env.steps):
                raise ValueError("Invariant step is outside the configured scope.")
        return self


def default_invariants() -> list[Invariant]:
    return [
        Invariant(id="expected_progress", check="progress"),
        Invariant(id="matching_projection", check="projection", severity="high"),
        Invariant(id="single_message_delivery", check="unique_message"),
        Invariant(id="valid_event_payload", check="payload"),
        Invariant(id="causal_delivery", check="order"),
        Invariant(id="service_accepts_delivery", check="availability", severity="high"),
        Invariant(id="notification_delivered", check="notification"),
    ]
