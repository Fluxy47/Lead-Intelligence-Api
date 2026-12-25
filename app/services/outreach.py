"""Creates outreach drafts with the agent, and lets a person approve or reject them.

A draft can only leave the pending state through `review`, which needs a reviewer name. The agent
has no tool for it, and the database refuses any other way.
"""

import logging
import time
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agent.runner import PROMPT_VERSION, ToolClient, run_agent
from app.agent.tools import NAME_PLACEHOLDER, find_warnings
from app.config import ASSISTANT_PASSAGES, GROQ_MODEL
from app.db.models import Lead, LeadAnalysisRecord, OutreachDraft
from app.exceptions import (
    AssistantUnavailableError,
    DraftAlreadyReviewedError,
    DraftExistsError,
    LeadNotReadyError,
    NotFoundError,
)
from app.knowledge.embeddings import EmbeddingError
from app.knowledge.search import Embedder, Passage, search

logger = logging.getLogger("lead_api")

OPEN_STATUSES = ("pending", "approved")


class LeadWorkspace:
    """What the agent may read about one lead. No name or email is ever returned."""

    def __init__(self, session: Session, embedder: Embedder, lead: Lead) -> None:
        self._session = session
        self._embedder = embedder
        self._lead_id = lead.lead_id
        self._email = lead.email

    def search(self, query: str) -> list[Passage]:
        """Search the documents."""
        passages = search(
            self._session, self._embedder, query, limit=ASSISTANT_PASSAGES, mode="vector"
        )
        self._session.commit()
        return passages

    def previous_enquiries(self) -> str:
        """Say how often the same address wrote before."""
        dates = self._session.scalars(
            select(Lead.received_at)
            .where(func.lower(Lead.email) == self._email.lower(), Lead.lead_id != self._lead_id)
            .order_by(Lead.received_at.desc())
        ).all()
        self._session.commit()
        if not dates:
            return "None. This is the first contact."
        return f"{len(dates)} earlier enquiries, the last one on {dates[0]:%d %B %Y}."


def _latest_analysis(session: Session, lead_id: uuid.UUID) -> LeadAnalysisRecord | None:
    """Return the newest analysis of a lead."""
    return session.scalar(
        select(LeadAnalysisRecord)
        .where(LeadAnalysisRecord.lead_id == lead_id)
        .order_by(LeadAnalysisRecord.created_at.desc(), LeadAnalysisRecord.id.desc())
        .limit(1)
    )


def create_draft(
    session: Session, embedder: Embedder, client: ToolClient, lead_id: uuid.UUID
) -> OutreachDraft:
    """Run the agent for a scored lead and save the draft as pending."""
    lead = session.scalar(select(Lead).where(Lead.lead_id == lead_id))
    if lead is None:
        raise NotFoundError("lead")
    analysis = _latest_analysis(session, lead_id)
    if analysis is None or analysis.status != "succeeded":
        raise LeadNotReadyError("The lead has no score yet.")
    if analysis.recommended_action == "discard":
        raise LeadNotReadyError("The lead was marked as not worth contacting.")
    existing = session.scalar(
        select(OutreachDraft.status).where(
            OutreachDraft.lead_id == lead_id, OutreachDraft.status.in_(OPEN_STATUSES)
        )
    )
    if existing:
        raise DraftExistsError()
    session.commit()

    started = time.perf_counter()
    try:
        run = run_agent(
            client,
            LeadWorkspace(session, embedder, lead),
            company=lead.company,
            message=lead.message,
            intent=analysis.intent,
            action=analysis.recommended_action,
        )
    except EmbeddingError as exc:
        session.rollback()
        logger.error("Draft failed for lead %s: %s", lead_id, exc)
        raise AssistantUnavailableError() from exc

    draft = OutreachDraft(
        draft_id=uuid.uuid4(),
        lead_id=lead_id,
        status="failed" if run.draft is None else "pending",
        steps=run.steps,
        model=GROQ_MODEL,
        prompt_version=PROMPT_VERSION,
        llm_calls=run.llm_calls,
        prompt_tokens=run.prompt_tokens,
        completion_tokens=run.completion_tokens,
        latency_ms=round((time.perf_counter() - started) * 1000),
        error_type=run.error_type,
    )
    if run.draft is not None:
        numbers = sorted(set(run.draft.source_numbers))
        sources = [run.toolbox.passages[number - 1] for number in numbers]
        draft.subject = run.draft.subject.replace(NAME_PLACEHOLDER, lead.name)
        draft.body = run.draft.body.replace(NAME_PLACEHOLDER, lead.name)
        draft.sources = [
            {"document": p.path, "section": p.heading, "content": p.content} for p in sources
        ]
        draft.warnings = find_warnings(run.draft, sources, lead.message)
    session.add(draft)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise DraftExistsError() from exc
    if draft.status == "failed":
        logger.error("Draft failed for lead %s: %s", lead_id, run.error_type)
        raise AssistantUnavailableError()
    logger.info("Draft %s is waiting for review, %s steps", draft.draft_id, len(run.steps))
    return draft


def review(
    session: Session,
    draft_id: uuid.UUID,
    *,
    decision: str,
    reviewer: str,
    note: str | None = None,
    subject: str | None = None,
    body: str | None = None,
) -> OutreachDraft:
    """Approve or reject a pending draft, exactly once. The agent's own text is never changed."""
    draft = session.scalar(select(OutreachDraft).where(OutreachDraft.draft_id == draft_id))
    if draft is None:
        raise NotFoundError("draft")
    approved = decision == "approved"
    changed = session.execute(
        update(OutreachDraft)
        .where(OutreachDraft.draft_id == draft_id, OutreachDraft.status == "pending")
        .values(
            status=decision,
            reviewed_by=reviewer,
            reviewed_at=func.now(),
            review_note=note,
            final_subject=(subject or draft.subject) if approved else None,
            final_body=(body or draft.body) if approved else None,
        )
        .execution_options(synchronize_session=False)
    ).rowcount
    session.commit()
    if changed == 0:
        raise DraftAlreadyReviewedError()
    session.refresh(draft)
    logger.info("Draft %s was %s by %s", draft_id, decision, reviewer)
    return draft


def list_drafts(session: Session, status: str, limit: int = 50) -> list[tuple]:
    """Return drafts with their lead and newest score, oldest first."""
    drafts = session.execute(
        select(OutreachDraft, Lead)
        .join(Lead, Lead.lead_id == OutreachDraft.lead_id)
        .where(OutreachDraft.status == status)
        .order_by(OutreachDraft.created_at)
        .limit(limit)
    ).all()
    return [(draft, lead, _latest_analysis(session, lead.lead_id)) for draft, lead in drafts]
