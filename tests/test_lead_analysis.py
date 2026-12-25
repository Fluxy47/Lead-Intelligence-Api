import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Lead, LeadAnalysisRecord
from app.db.session import engine
from app.llm.exceptions import LLMAuthError
from app.services import analysis as analysis_service

VALID_LEAD = {
    "name": "Ali",
    "email": "ali@example.com",
    "message": "We need a CRM for 50 people, budget 8k.",
}


def _rows(model):
    """Read every row of a table."""
    with Session(engine) as session:
        return list(session.scalars(select(model)))


def test_analysis_is_returned_and_stored(client):
    response = client.post("/lead", json=VALID_LEAD)

    body = response.json()
    assert response.status_code == 201
    assert body["analysis_status"] == "succeeded"
    assert body["analysis"] == {
        "lead_score": 85,
        "intent": "purchase_inquiry",
        "reason": "Clear need.",
        "recommended_action": "contact_immediately",
    }
    row = _rows(LeadAnalysisRecord)[0]
    assert str(row.lead_id) == body["lead_id"]
    assert (row.status, row.lead_score, row.attempts) == ("succeeded", 85, 1)
    assert (row.model, row.prompt_version) == ("fake-model", "v1")
    assert (row.prompt_tokens, row.completion_tokens, row.latency_ms) == (100, 20, 250)


def test_llm_failure_keeps_the_lead(client, fake_llm):
    fake_llm.error = LLMAuthError("bad key")

    response = client.post("/lead", json=VALID_LEAD)

    body = response.json()
    assert response.status_code == 201
    assert body["analysis_status"] == "failed"
    assert body["analysis"] is None
    assert len(_rows(Lead)) == 1
    row = _rows(LeadAnalysisRecord)[0]
    assert (row.status, row.error_type, row.lead_score) == ("failed", "LLMAuthError", None)


def test_unsaved_analysis_still_returns_the_lead(client, monkeypatch):
    def broken_record(client, lead):
        """Build a row the database will refuse."""
        return LeadAnalysisRecord(
            lead_id=lead.lead_id, status="nonsense", model="m", prompt_version="v1", attempts=1
        )

    monkeypatch.setattr(analysis_service, "_build_record", broken_record)

    response = client.post("/lead", json=VALID_LEAD)

    assert response.status_code == 201
    assert response.json()["analysis_status"] == "failed"
    assert len(_rows(Lead)) == 1
    assert _rows(LeadAnalysisRecord) == []


def test_rejected_lead_never_reaches_the_llm(client, fake_llm):
    response = client.post("/lead", json={**VALID_LEAD, "email": "x@mailinator.com"})

    assert response.status_code == 400
    assert fake_llm.calls == 0


def test_database_rejects_out_of_range_score(client):
    client.post("/lead", json=VALID_LEAD)
    lead_id = _rows(Lead)[0].lead_id
    with Session(engine) as session, pytest.raises(IntegrityError):
        session.add(
            LeadAnalysisRecord(
                lead_id=lead_id,
                status="succeeded",
                lead_score=101,
                intent="spam",
                reason="r",
                recommended_action="discard",
                model="m",
                prompt_version="v1",
                attempts=1,
            )
        )
        session.commit()
