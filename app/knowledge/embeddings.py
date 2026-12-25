"""Turns text into vectors with a local Ollama model. Similar meanings give similar vectors."""

import httpx

DIMENSIONS = 768


class EmbeddingError(Exception):
    """Ollama could not produce usable vectors."""


class OllamaEmbedder:
    def __init__(
        self, *, base_url: str, model: str, timeout_seconds: float, http: httpx.Client | None = None
    ) -> None:
        self.model = model
        self._url = f"{base_url.rstrip('/')}/api/embed"
        self._timeout_seconds = timeout_seconds
        self._http = http if http is not None else httpx.Client()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed passages that will be searched."""
        return self._embed([f"search_document: {text}" for text in texts])

    def embed_query(self, text: str) -> list[float]:
        """Embed a question."""
        return self._embed([f"search_query: {text}"])[0]

    def _embed(self, texts: list[str]) -> list[list[float]]:
        """Call Ollama and check the number and size of the vectors."""
        try:
            response = self._http.post(
                self._url,
                json={"model": self.model, "input": texts, "truncate": False},
                timeout=self._timeout_seconds,
            )
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"Ollama could not be reached: {type(exc).__name__}") from exc
        if not response.is_success:
            raise EmbeddingError(f"Ollama returned HTTP {response.status_code}: {response.text[:200]}")
        try:
            vectors = response.json()["embeddings"]
        except (ValueError, KeyError, TypeError) as exc:
            raise EmbeddingError("Ollama returned an unexpected body") from exc
        if len(vectors) != len(texts) or any(len(vector) != DIMENSIONS for vector in vectors):
            raise EmbeddingError(f"Expected {len(texts)} vectors with {DIMENSIONS} numbers each")
        return vectors
