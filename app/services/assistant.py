"""Answers a question from the knowledge base and logs every attempt."""

import logging
import time
from dataclasses import dataclass

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import ASSISTANT_PASSAGES, GROQ_MODEL, LLM_DEADLINE_SECONDS
from app.db.models import AssistantAnswer
from app.exceptions import AssistantUnavailableError, KnowledgeBaseEmptyError
from app.knowledge.answerer import PROMPT_VERSION, answer_question
from app.knowledge.embeddings import EmbeddingError
from app.knowledge.search import Embedder, Passage, search
from app.llm.analyzer import CompletionClient
from app.llm.exceptions import LLMAnalysisFailedError
from app.llm.retry import RetryPolicy, run_with_retry

logger = logging.getLogger("lead_api")

RETRY_POLICY = RetryPolicy(deadline_seconds=LLM_DEADLINE_SECONDS)


@dataclass(frozen=True)
class AssistantResult:
    answered: bool
    answer: str
    sources: list[tuple[int, Passage]]
    passages: list[Passage]
    tokens: int


def _log(session: Session, record: AssistantAnswer) -> None:
    """Save the log row. A logging problem never hides the answer."""
    try:
        session.add(record)
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        logger.exception("Could not save the assistant log row")


def ask(
    session: Session, embedder: Embedder, llm: CompletionClient, question: str, request_id: str
) -> AssistantResult:
    """Search, answer with citations and log the result."""
    started = time.perf_counter()

    def record(status: str, **fields) -> AssistantAnswer:
        """Build a log row with the fields every outcome shares."""
        return AssistantAnswer(
            request_id=request_id,
            status=status,
            question=question,
            model=GROQ_MODEL,
            prompt_version=PROMPT_VERSION,
            latency_ms=round((time.perf_counter() - started) * 1000),
            **fields,
        )

    try:
        passages = search(session, embedder, question, limit=ASSISTANT_PASSAGES, mode="vector")
    except EmbeddingError as exc:
        logger.error("Assistant search failed: %s", exc)
        session.rollback()
        _log(session, record("failed", error_type="EmbeddingError"))
        raise AssistantUnavailableError() from exc
    session.commit()
    if not passages:
        raise KnowledgeBaseEmptyError()

    try:
        result, attempts = run_with_retry(
            lambda feedback: answer_question(llm, question, passages, feedback), RETRY_POLICY
        )
    except LLMAnalysisFailedError as exc:
        error_type = type(exc.last_error).__name__
        logger.error("Assistant answer failed after %s attempt(s): %s", exc.attempts, error_type)
        _log(session, record("failed", error_type=error_type, attempts=exc.attempts))
        raise AssistantUnavailableError() from exc

    sources = [(number, passages[number - 1]) for number in result.cited]
    _log(
        session,
        record(
            "answered" if result.answered else "not_found",
            answer=result.text,
            sources=[{"document": p.path, "section": p.heading} for _, p in sources],
            attempts=attempts,
            prompt_tokens=result.llm.prompt_tokens,
            completion_tokens=result.llm.completion_tokens,
        ),
    )
    tokens = (result.llm.prompt_tokens or 0) + (result.llm.completion_tokens or 0)
    return AssistantResult(result.answered, result.text, sources, passages, tokens)
