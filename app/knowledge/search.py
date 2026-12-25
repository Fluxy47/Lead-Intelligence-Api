"""Finds the passages that fit a question best, by meaning and by exact words."""

from dataclasses import dataclass
from typing import Literal, Protocol

from sqlalchemy import text
from sqlalchemy.orm import Session

SearchMode = Literal["hybrid", "vector", "keyword"]
CANDIDATES = 20

_VECTOR_HITS = """
    SELECT id, row_number() OVER (ORDER BY embedding <=> CAST(:embedding AS vector), id) AS rank
    FROM document_chunks
    ORDER BY rank
    LIMIT :candidates
"""
_KEYWORD_HITS = """
    SELECT c.id, row_number() OVER (ORDER BY ts_rank(c.search, q.query) DESC, c.id) AS rank
    FROM document_chunks c,
         (SELECT replace(plainto_tsquery('english', :question)::text, '&', '|')::tsquery AS query) q
    WHERE c.search @@ q.query
    ORDER BY rank
    LIMIT :candidates
"""
_HITS = {
    "vector": _VECTOR_HITS,
    "keyword": _KEYWORD_HITS,
    "hybrid": f"({_VECTOR_HITS}) UNION ALL ({_KEYWORD_HITS})",
}
_SEARCH = """
WITH hits AS ({hits}),
scored AS (
    SELECT id, sum(1.0 / (60 + rank)) AS score FROM hits GROUP BY id
)
SELECT d.path, d.title, c.heading, c.content, s.score::float AS score
FROM scored s
JOIN document_chunks c ON c.id = s.id
JOIN documents d ON d.id = c.document_id
ORDER BY s.score DESC, c.id
LIMIT :limit
"""


class Embedder(Protocol):
    """Anything that can turn text into vectors."""

    model: str

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


@dataclass(frozen=True)
class Passage:
    path: str
    title: str
    heading: str
    content: str
    score: float


def search(
    session: Session,
    embedder: Embedder,
    question: str,
    *,
    limit: int,
    mode: SearchMode = "hybrid",
) -> list[Passage]:
    """Return the best passages, best first.

    Hybrid mode adds up 1 / (60 + rank) from both searches, so a passage that ranks well in
    both beats one that ranks well in only one.
    """
    parameters = {"question": question, "candidates": CANDIDATES, "limit": limit}
    if mode != "keyword":
        parameters["embedding"] = str(embedder.embed_query(question))
    rows = session.execute(text(_SEARCH.format(hits=_HITS[mode])), parameters)
    return [Passage(**row) for row in rows.mappings()]
