"""The chat model used for service-request analysis: an OpenAI-compatible proxy configured in backend/.env."""
from __future__ import annotations

from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from app.agent_rag.settings import AgentSettings


def prompt_cache_settings(settings: AgentSettings, feature: str | None = None) -> dict[str, str]:
    """Optional OpenAI prompt_cache_key; sent only when configured. Each feature has its own prefix, so its own key."""
    key = settings.llm_prompt_cache_key
    if not key:
        return {}
    return {'openai_prompt_cache_key': f'{key}-{feature}' if feature else key}


def log_usage(logger, feature: str, usage) -> None:
    """Counts only, never request text. cache_read_tokens shows provider prompt-cache hits."""
    logger.info('%s usage: requests=%s tool_calls=%s input_tokens=%s output_tokens=%s cache_read_tokens=%s', feature,
                usage.requests, usage.tool_calls, usage.input_tokens, usage.output_tokens, usage.cache_read_tokens)


def make_llm(settings: AgentSettings):
    """Chat model over the configured proxy; the caller closes the returned client."""
    from openai import AsyncOpenAI
    client = AsyncOpenAI(base_url=settings.llm_base_url, api_key=settings.llm_api_key or "no-key",
                         timeout=settings.llm_timeout_seconds, max_retries=0)
    return OpenAIChatModel(settings.llm_model, provider=OpenAIProvider(openai_client=client)), client
