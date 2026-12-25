"""Scores a saved lead with the LLM and stores the outcome, success or failure."""

import logging

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import GROQ_MODEL, LLM_DEADLINE_SECONDS
from app.db.models import Lead, LeadAnalysisRecord
from app.llm.analyzer import PROMPT_VERSION, CompletionClient
from app.llm.exceptions import LLMAnalysisFailedError
from app.llm.retry import RetryPolicy, analyze_lead_with_retry

logger = logging.getLogger("lead_api")

RETRY_POLICY = RetryPolicy(deadline_seconds=LLM_DEADLINE_SECONDS)


def _build_record(client: CompletionClient, lead: Lead) -> LeadAnalysisRecord:
    """Run the LLM and turn the result, or the failure, into a database row."""
    try:
        result = analyze_lead_with_retry(
            client, message=lead.message, company=lead.company, policy=RETRY_POLICY
        )
    except LLMAnalysisFailedError as exc:
        error_type = type(exc.last_error).__name__
        logger.error(
            "Lead analysis failed: %s after %s attempt(s): %s",
            lead.lead_id,
            exc.attempts,
            error_type,
        )
        return LeadAnalysisRecord(
            lead_id=lead.lead_id,
            status="failed",
            error_type=error_type,
            model=GROQ_MODEL,
            prompt_version=PROMPT_VERSION,
            attempts=exc.attempts,
        )
    return LeadAnalysisRecord(
        lead_id=lead.lead_id,
        status="succeeded",
        lead_score=result.analysis.lead_score,
        intent=result.analysis.intent,
        reason=result.analysis.reason,
        recommended_action=result.analysis.recommended_action,
        model=result.llm.model,
        prompt_version=PROMPT_VERSION,
        attempts=result.attempts,
        prompt_tokens=result.llm.prompt_tokens,
        completion_tokens=result.llm.completion_tokens,
        latency_ms=round(result.llm.latency_seconds * 1000),
    )


def analyze_and_store(
    session: Session, client: CompletionClient, lead: Lead
) -> LeadAnalysisRecord | None:
    """Analyze a lead that is already committed. Never raises for LLM or database errors.

    Returns None only when the analysis row itself could not be saved.
    """
    record = _build_record(client, lead)
    try:
        session.add(record)
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        logger.exception("Could not save analysis for lead %s", lead.lead_id)
        return None
    logger.info(
        "Lead analysis stored: %s status=%s score=%s attempts=%s",
        lead.lead_id,
        record.status,
        record.lead_score,
        record.attempts,
    )
    return record
