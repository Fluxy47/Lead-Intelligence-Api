"""Builds the LLM clients the API shares across requests."""

from functools import lru_cache

from app import config
from app.llm.client import LLMClient


@lru_cache
def get_llm_client() -> LLMClient:
    """FastAPI dependency: create the client on first use, then reuse it."""
    return LLMClient(
        api_key=config.GROQ_API_KEY,
        model=config.GROQ_MODEL,
        api_url=config.LLM_API_URL,
        timeout_seconds=config.LLM_TIMEOUT_SECONDS,
        max_completion_tokens=config.LLM_MAX_COMPLETION_TOKENS,
    )


@lru_cache
def get_agent_client() -> LLMClient:
    """FastAPI dependency: a client with more time and room, because an email is longer."""
    return LLMClient(
        api_key=config.GROQ_API_KEY,
        model=config.GROQ_MODEL,
        api_url=config.LLM_API_URL,
        timeout_seconds=20,
        max_completion_tokens=2048,
    )
