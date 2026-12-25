import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.models import Failure, Lead, LeadAnalysisRecord, RejectedLead
from app.db.session import engine
from app.llm.exceptions import LLMAuthError
from scripts.rescore_failed import rescore, unscored_leads

NOW = datetime.now(timezone.utc)


def _add_lead(session, *, company, hours_ago=1, scores=()):
    """Save a lead with one analysis per score. None means a failed analysis."""
    lead = Lead(
        lead_id=uuid.uuid4(),
        request_id="t",
        received_at=NOW - timedelta(hours=hours_ago),
        name="Secret Name",
        email="secret@example.com",
        company=company,
        message="secret message",
    )
    session.add(lead)
    session.flush()
    for position, score in enumerate(scores):
        fields = (
            {"status": "failed", "error_type": "LLMTimeoutError"}
            if score is None
            else {
                "status": "succeeded",
                "lead_score": score,
                "intent": "purchase_inquiry",
                "reason": "secret reason",
                "recommended_action": "nurture",
                "prompt_tokens": 100,
                "completion_tokens": 20,
            }
        )
        session.add(
            LeadAnalysisRecord(
                lead_id=lead.lead_id,
                model="m",
                prompt_version="v1",
                attempts=1,
                created_at=NOW - timedelta(minutes=30 - position),
                **fields,
            )
        )
    return lead


def _digest(session):
    """Read the digest row."""
    session.flush()
    return session.execute(text("SELECT * FROM daily_digest")).mappings().one()


def test_empty_digest():
    with Session(engine) as session:
        digest = _digest(session)

    assert (digest["leads"], digest["hot"], digest["tokens"]) == (0, 0, 0)
    assert digest["average_score"] is None
    assert digest["priority_leads"] == []


def test_digest_counts_recent_leads_and_ranks_them():
    with Session(engine) as session:
        _add_lead(session, company="Warm", scores=[60])
        _add_lead(session, company="Hot", scores=[90])
        _add_lead(session, company="Cold", scores=[10])
        _add_lead(session, company="Old", hours_ago=30, scores=[95])
        _add_lead(session, company="Broken", scores=[None])
        _add_lead(session, company="Never analyzed")
        session.add(RejectedLead(request_id="r", http_status=400, error_code="X", message="m"))
        session.add(Failure(request_id="f"))
        digest = _digest(session)

    assert (digest["leads"], digest["hot"], digest["unscored"]) == (5, 1, 2)
    assert (digest["rejected"], digest["failures"]) == (1, 1)
    assert [lead["company"] for lead in digest["priority_leads"]] == ["Hot", "Warm"]


def test_digest_uses_only_the_latest_analysis():
    with Session(engine) as session:
        _add_lead(session, company="Rescored", scores=[None, 85])
        digest = _digest(session)

    assert (digest["leads"], digest["hot"], digest["unscored"]) == (1, 1, 0)


def test_digest_has_no_personal_data():
    with Session(engine) as session:
        _add_lead(session, company="Acme", scores=[90])
        digest = _digest(session)

    assert "secret" not in str(dict(digest)).lower()


def test_rescore_fixes_failed_leads_only(fake_llm):
    with Session(engine, expire_on_commit=False) as session:
        _add_lead(session, company="Broken", scores=[None])
        _add_lead(session, company="Never analyzed")
        _add_lead(session, company="Fine", scores=[40])
        session.commit()

        assert rescore(session, fake_llm) == (2, 2)
        assert unscored_leads(session) == []
        assert fake_llm.calls == 2


def test_rescore_keeps_going_when_the_llm_is_still_down(fake_llm):
    fake_llm.error = LLMAuthError("bad key")
    with Session(engine, expire_on_commit=False) as session:
        _add_lead(session, company="Broken", scores=[None])
        session.commit()

        assert rescore(session, fake_llm) == (1, 0)
        assert len(unscored_leads(session)) == 1
