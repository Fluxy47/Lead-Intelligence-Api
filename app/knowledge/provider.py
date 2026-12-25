"""Builds the one embedder the API shares across requests."""

from functools import lru_cache

from app import config
from app.knowledge.embeddings import OllamaEmbedder


@lru_cache
def get_embedder() -> OllamaEmbedder:
    """FastAPI dependency: create the embedder on first use, then reuse it."""
    return OllamaEmbedder(
        base_url=config.OLLAMA_URL,
        model=config.EMBEDDING_MODEL,
        timeout_seconds=config.EMBEDDING_TIMEOUT_SECONDS,
    )
