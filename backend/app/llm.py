from dataclasses import dataclass
from typing import Literal

from openai import OpenAI

from .config import Settings


@dataclass(frozen=True)
class LLMProvider:
    client: OpenAI
    model: str
    reasoning_effort: str = ""


ProviderIssue = Literal["disabled", "missing_api_key", "missing_model"]


def provider_issue(settings: Settings) -> ProviderIssue | None:
    if settings.llm_provider == "disabled":
        return "disabled"
    if settings.llm_api_key is None or not settings.llm_api_key.get_secret_value().strip():
        return "missing_api_key"
    if not settings.llm_model or not settings.llm_model.strip():
        return "missing_model"
    return None


def build_llm_provider(settings: Settings) -> LLMProvider | None:
    model = settings.llm_model
    api_key = settings.llm_api_key
    if provider_issue(settings) is not None or model is None or api_key is None:
        return None
    return LLMProvider(
        client=OpenAI(api_key=api_key.get_secret_value(), base_url=settings.llm_base_url),
        model=model.strip(), reasoning_effort=settings.llm_reasoning_effort,
    )
