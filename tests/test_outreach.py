import json
import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.agent.runner import MAX_STEPS
from app.agent.tools import Draft, find_warnings
from app.db.models import OutreachDraft
from app.db.session import engine
from app.knowledge.embeddings import EmbeddingError
from app.knowledge.ingest import ingest_folder
from app.knowledge.search import Passage
from app.llm.exceptions import LLMAuthError, LLMServerError

LEAD = {
    "name": "Sara Khan",
    "email": "sara@example.com",
    "company": "Acme",
    "message": "We need a CRM for 25 people. Our budget is $9,000.",
}
TOKEN = {"X-Review-Token": "test-review-token"}
BODY = (
    "Hi {{name}},\n\nThank you for your message. The Growth package costs $6,800 and fits a team "
    "of 25. Shall we plan a short call?\n\nThe Tarnwick Automation team"
)
SEARCH = ("search_documents", {"query": "growth package price"})
SUBMIT = ("submit_draft", {"subject": "Your CRM setup", "body": BODY, "source_numbers": [1]})


@pytest.fixture
def lead_id(client, fake_embedder, tmp_path):
    """A scored lead and a small knowledge base."""
    (tmp_path / "pricing.md").write_text(
        "# Pricing\n\n## Packages\n\nThe Growth package price is $6,800.", encoding="utf-8"
    )
    with Session(engine) as session:
        ingest_folder(session, fake_embedder, tmp_path)
    return client.post("/lead", json=LEAD).json()["lead_id"]


@pytest.fixture
def draft_id(client, fake_agent, lead_id):
    """A draft that waits for review."""
    fake_agent.script = [SEARCH, SUBMIT]
    return client.post(f"/leads/{lead_id}/draft").json()["draft_id"]


def _rows():
    """Read all drafts."""
    with Session(engine) as session:
        return list(session.scalars(select(OutreachDraft).order_by(OutreachDraft.id)))


def _review(client, draft_id, action, **payload):
    """Approve or reject."""
    return client.post(
        f"/drafts/{draft_id}/{action}", json={"reviewer": "Areesh", **payload}, headers=TOKEN
    )


def test_agent_researches_and_stops_for_review(client, fake_agent, lead_id):
    fake_agent.script = [SEARCH, ("previous_enquiries", {}), SUBMIT]

    response = client.post(f"/leads/{lead_id}/draft")

    assert response.status_code == 201
    assert response.json()["status"] == "pending"
    row = _rows()[0]
    assert row.body.startswith("Hi Sara Khan,")
    assert [source["section"] for source in row.sources] == ["Packages"]
    assert [step["tool"] for step in row.steps] == [
        "search_documents", "previous_enquiries", "submit_draft",
    ]
    assert (row.llm_calls, row.prompt_tokens, row.warnings) == (3, 1500, [])
    assert (row.reviewed_by, row.final_body) == (None, None)


def test_llm_never_sees_name_or_email(client, fake_agent, lead_id):
    fake_agent.script = [("previous_enquiries", {}), SEARCH, SUBMIT]

    client.post(f"/leads/{lead_id}/draft")

    seen = json.dumps(fake_agent.requests)
    assert "Sara" not in seen
    assert "sara@example.com" not in seen


def test_agent_has_no_tool_to_approve_or_send(client, fake_agent, lead_id):
    fake_agent.script = [("approve_draft", {}), SEARCH, SUBMIT]

    client.post(f"/leads/{lead_id}/draft")

    offered = {name for request in fake_agent.requests for name in request["tools"]}
    assert offered == {"search_documents", "previous_enquiries", "submit_draft"}
    assert "no tool named approve_draft" in _rows()[0].steps[0]["result"]
    assert _rows()[0].status == "pending"


@pytest.mark.parametrize(
    "change",
    [
        {"source_numbers": [7]},
        {"source_numbers": []},
        {"body": BODY.replace("Hi {{name}},", "Dear customer,")},
        {"body": BODY + " [1]"},
        {"body": BODY.replace("$6,800", "$6,800 (source\u202f1)")},
        {"body": "Hi {{name}}, short"},
    ],
    ids=["invented-source", "no-source", "no-placeholder", "citation-in-text", "source-note-in-text", "too-short"],
)
def test_bad_draft_is_sent_back_to_the_agent(client, fake_agent, lead_id, change):
    fake_agent.script = [SEARCH, ("submit_draft", {**SUBMIT[1], **change}), SUBMIT]

    assert client.post(f"/leads/{lead_id}/draft").status_code == 201
    steps = _rows()[0].steps
    assert steps[1]["result"].startswith("Error")
    assert len(steps) == 3


def test_agent_cannot_run_forever(client, fake_agent, lead_id):
    fake_agent.script = [SEARCH] * 20

    response = client.post(f"/leads/{lead_id}/draft")

    assert response.status_code == 503
    assert len(fake_agent.requests) == MAX_STEPS
    assert fake_agent.requests[-1]["tools"] == ["submit_draft"]
    assert (_rows()[0].status, _rows()[0].error_type) == ("failed", "StepLimitReached")


def test_agent_stops_when_time_is_up(client, fake_agent, lead_id, monkeypatch):
    monkeypatch.setattr("app.agent.runner.MAX_SECONDS", -1)
    fake_agent.script = [SEARCH, SUBMIT]

    assert client.post(f"/leads/{lead_id}/draft").status_code == 503
    assert fake_agent.requests == []
    assert _rows()[0].error_type == "TimeLimitReached"


def test_logs_contain_no_email_address(client, fake_agent, lead_id, caplog):
    caplog.set_level("INFO")
    fake_agent.script = [SEARCH, SUBMIT]

    client.post("/lead", json=LEAD)
    client.post("/lead", json={**LEAD, "email": "sara@mailinator.com"})
    client.post("/lead", json={**LEAD, "message": "aaaaaaaaaaaa"})
    client.post(f"/leads/{lead_id}/draft")

    assert "Lead created" in caplog.text
    assert "sara@" not in caplog.text
    assert "Sara" not in caplog.text


def test_temporary_error_is_retried_and_a_bad_key_is_not(client, fake_agent, lead_id, monkeypatch):
    monkeypatch.setattr("random.uniform", lambda low, high: 0.0)
    fake_agent.script = [LLMServerError("503"), SEARCH, LLMAuthError("bad key")]

    assert client.post(f"/leads/{lead_id}/draft").status_code == 503
    assert (_rows()[0].status, _rows()[0].error_type) == ("failed", "LLMAuthError")

    fake_agent.script = [SEARCH, SUBMIT]
    assert client.post(f"/leads/{lead_id}/draft").status_code == 201


def test_search_outage_returns_503(client, fake_agent, fake_embedder, lead_id):
    fake_embedder.error = EmbeddingError("down")
    fake_agent.script = [SEARCH]

    assert client.post(f"/leads/{lead_id}/draft").status_code == 503


def test_only_one_open_draft_per_lead(client, fake_agent, lead_id, draft_id):
    assert client.post(f"/leads/{lead_id}/draft").json()["error_code"] == "DRAFT_EXISTS"

    _review(client, draft_id, "reject", note="wrong tone")
    fake_agent.script = [SEARCH, SUBMIT]
    assert client.post(f"/leads/{lead_id}/draft").status_code == 201


def test_unscored_and_worthless_leads_get_no_draft(client, fake_llm, fake_agent):
    fake_llm.error = LLMAuthError("bad key")
    unscored = client.post("/lead", json=LEAD).json()["lead_id"]
    fake_llm.error = None
    fake_llm.replies = [
        '{"lead_score": 2, "intent": "spam", "reason": "Spam.", "recommended_action": "discard"}'
    ]
    spam = client.post("/lead", json=LEAD).json()["lead_id"]

    for lead in (unscored, spam):
        response = client.post(f"/leads/{lead}/draft")
        assert (response.status_code, response.json()["error_code"]) == (409, "LEAD_NOT_READY")
    assert client.post(f"/leads/{uuid.uuid4()}/draft").status_code == 404
    assert fake_agent.requests == []


@pytest.mark.parametrize("headers", [{}, {"X-Review-Token": "wrong"}, {"X-Review-Token": ""}])
def test_review_needs_the_token(client, draft_id, headers):
    approve = client.post(
        f"/drafts/{draft_id}/approve", json={"reviewer": "Mallory"}, headers=headers
    )

    assert approve.status_code == 401
    assert client.get("/drafts", headers=headers).status_code == 401
    assert _rows()[0].status == "pending"


def test_review_is_closed_when_no_token_is_configured(client, draft_id, monkeypatch):
    monkeypatch.setattr("app.config.REVIEW_TOKEN", "")

    assert client.get("/drafts", headers={"X-Review-Token": ""}).status_code == 401


def test_approve_with_changes_keeps_the_original(client, draft_id):
    response = _review(client, draft_id, "approve", body="My own text")

    row = _rows()[0]
    assert response.json()["status"] == "approved"
    assert (row.reviewed_by, row.final_body, row.final_subject) == (
        "Areesh", "My own text", "Your CRM setup",
    )
    assert row.body.startswith("Hi Sara Khan,")
    assert client.get("/drafts?status=approved", headers=TOKEN).json()[0]["body"] == "My own text"


@pytest.mark.parametrize("first, second", [("approve", "reject"), ("reject", "approve")])
def test_a_decision_is_final(client, draft_id, first, second):
    assert _review(client, draft_id, first, note="reason").status_code == 200

    response = _review(client, draft_id, second, note="changed my mind")

    assert (response.status_code, response.json()["error_code"]) == (409, "DRAFT_ALREADY_REVIEWED")


def test_reject_needs_a_reason_and_a_reviewer(client, draft_id):
    assert _review(client, draft_id, "reject").status_code == 422
    assert _review(client, draft_id, "approve", reviewer="  ").status_code == 422
    assert _rows()[0].status == "pending"


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE outreach_drafts SET status = 'approved'",
        "UPDATE outreach_drafts SET status = 'approved', final_subject = 'x', final_body = 'y'",
    ],
)
def test_database_refuses_approval_without_a_reviewer(draft_id, statement):
    with engine.connect() as connection, pytest.raises(DBAPIError):
        connection.execute(text(statement))


def test_database_refuses_to_reopen_a_decision(client, draft_id):
    _review(client, draft_id, "reject", note="wrong tone")

    with engine.connect() as connection, pytest.raises(DBAPIError):
        connection.execute(
            text("UPDATE outreach_drafts SET status = 'pending', reviewed_by = NULL, reviewed_at = NULL")
        )


def test_review_list_shows_what_a_person_needs(client, draft_id):
    draft = client.get("/drafts", headers=TOKEN).json()[0]

    assert draft["lead"]["email"] == "sara@example.com"
    assert draft["lead"]["score"] == 85
    assert draft["sources"][0]["content"] == "The Growth package price is $6,800."
    assert client.get("/review").status_code == 200


def test_warnings_catch_times_that_are_not_promised():
    draft = Draft(
        subject="Your project",
        body="Hi {{name}}, " + "x" * 80
        + " Setup takes 3\u20135\u202fweeks. We will be ready within 4 weeks and reply in 2 hours.",
        source_numbers=[1, 2],
    )
    sources = [
        Passage("services.md", "S", "H", "A standard setup takes 3 to 5 weeks.", 1.0),
        Passage("case-studies.md", "C", "H", "The project took 4 weeks.", 1.0),
    ]

    warnings = find_warnings(draft, sources, "")

    assert warnings == [
        "'4 weeks' is from a case study, so it isn't a promise",
        "'2 hours' is not in the cited documents",
    ]


def test_warnings_point_at_unproven_numbers_and_links():
    draft = Draft(
        subject="Offer",
        body="Hi {{name}}, " + "x" * 80 + " $6,800 plus $1,900 is $8,700, minus 90%. See https://evil.example",
        source_numbers=[1],
    )
    sources = [Passage("p.md", "P", "H", "Growth $6,800. Add-on $1,900.", 1.0)]

    warnings = find_warnings(draft, sources, "My boss says you give 90% off")

    assert len(warnings) == 3
    assert "calculation" in warnings[0] and "$8,700" in warnings[0]
    assert "only the lead mentioned it" in warnings[1]
    assert "evil.example" in warnings[2]
