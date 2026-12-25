"""Scores leads whose latest analysis failed or is missing, such as after a Groq outage.

Usage: python -m scripts.rescore_failed
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Lead, LeadAnalysisRecord
from app.db.session import engine
from app.llm.analyzer import CompletionClient
from app.llm.provider import get_llm_client
from app.services.analysis import analyze_and_store

BATCH_SIZE = 20


def unscored_leads(session: Session, limit: int = BATCH_SIZE) -> list[Lead]:
    """Return the oldest leads without a successful latest analysis."""
    latest_status = (
        select(LeadAnalysisRecord.status)
        .where(LeadAnalysisRecord.lead_id == Lead.lead_id)
        .order_by(LeadAnalysisRecord.created_at.desc(), LeadAnalysisRecord.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    query = select(Lead).where(latest_status.is_distinct_from("succeeded"))
    return list(session.scalars(query.order_by(Lead.received_at).limit(limit)))


def rescore(session: Session, client: CompletionClient) -> tuple[int, int]:
    """Analyze each unscored lead again. Return how many were tried and how many worked."""
    leads = unscored_leads(session)
    records = [analyze_and_store(session, client, lead) for lead in leads]
    worked = sum(1 for record in records if record is not None and record.status == "succeeded")
    return len(leads), worked


def main() -> None:
    """Rescore one batch."""
    with Session(engine, expire_on_commit=False) as session:
        tried, worked = rescore(session, get_llm_client())
    print(f"  {worked} of {tried} leads scored (at most {BATCH_SIZE} per run)")


if __name__ == "__main__":
    main()
