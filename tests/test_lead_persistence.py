import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.models import Lead
from app.db.session import engine, get_session
from app.main import app

VALID_LEAD = {
    "name": "Ali",
    "email": "ali@example.com",
    "message": "Interested in your services",
}


def _all_leads() -> list[Lead]:
    with Session(engine) as session:
        return list(session.scalars(select(Lead)))


def test_valid_lead_is_persisted(client):
    payload = {**VALID_LEAD, "company": "Acme"}
    response = client.post("/lead", json=payload, headers={"X-Request-ID": "test-req-1"})

    assert response.status_code == 201
    rows = _all_leads()
    assert len(rows) == 1
    row = rows[0]
    assert str(row.lead_id) == response.json()["lead_id"]
    assert row.request_id == "test-req-1"
    assert (row.name, row.email, row.company, row.message) == (
        "Ali",
        "ali@example.com",
        "Acme",
        VALID_LEAD["message"],
    )
    assert row.received_at.tzinfo is not None


def test_missing_company_is_stored_as_null(client):
    response = client.post("/lead", json=VALID_LEAD)

    assert response.status_code == 201
    assert _all_leads()[0].company is None


@pytest.mark.parametrize(
    "payload, expected_status",
    [
        ({**VALID_LEAD, "email": "test@mailinator.com"}, 400),
        ({**VALID_LEAD, "message": "aaaaaaaaaa"}, 400),
        ({**VALID_LEAD, "email": "not-an-email"}, 422),
    ],
    ids=["disposable-email", "low-effort-message", "invalid-email"],
)
def test_rejected_leads_are_not_persisted(client, payload, expected_status):
    response = client.post("/lead", json=payload)

    assert response.status_code == expected_status
    assert _all_leads() == []


def test_database_failure_returns_internal_error():
    dead_engine = create_engine(
        "postgresql+psycopg://nobody:nopass@127.0.0.1:1/nodb",
        connect_args={"connect_timeout": 2},
        hide_parameters=True,
    )

    def broken_session():
        with Session(dead_engine) as session:
            yield session

    app.dependency_overrides[get_session] = broken_session
    try:
        # raise_server_exceptions=False: Starlette re-raises unhandled errors
        # after the 500 handler responds; we want to inspect that response.
        with TestClient(app, raise_server_exceptions=False) as safe_client:
            response = safe_client.post(
                "/lead", json=VALID_LEAD, headers={"X-Request-ID": "test-req-fail"}
            )
    finally:
        app.dependency_overrides.pop(get_session, None)
        dead_engine.dispose()

    assert response.status_code == 500
    assert response.json()["error_code"] == "INTERNAL_ERROR"
    assert response.headers["X-Request-ID"] == "test-req-fail"
    assert VALID_LEAD["email"] not in response.text
    assert _all_leads() == []