"""Checks phase 5 with the real Ollama model, the real database and real Groq (3 calls)."""

import logging
import subprocess
import sys

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config
from app.db.models import AssistantAnswer, DocumentChunk
from app.db.session import engine
from app.knowledge.embeddings import OllamaEmbedder
from app.knowledge.provider import get_embedder
from app.knowledge.search import search
from app.main import app
from scripts.checks import check, finish, require_database
from scripts.ingest_docs import ensure_model, ingest

SEARCHES = [
    ("What does the Growth package cost?", "pricing.md"),
    ("Can I get my money back if I change my mind before you start?", "contracts-and-payment.md"),
    ("How fast do you react when everything is down?", "support.md"),
    ("Are you SOC 2 certified?", "security-and-data.md"),
    ("Do you set up Salesforce?", "services.md"),
    ("What happens on the first call?", "onboarding.md"),
    ("Which countries do you serve?", "company-overview.md"),
    ("Have you worked with a school before?", "case-studies.md"),
]


def ask(client: TestClient, question: str) -> tuple[int, dict]:
    """Ask through the real API."""
    response = client.post("/ask", json={"question": question})
    return response.status_code, response.json()


def check_answer(client: TestClient, question: str, expected: str, document: str) -> None:
    """Check that an answer has the right fact and cites the right file."""
    status, body = ask(client, question)
    cited = {source["document"] for source in body.get("sources", [])}
    check(
        f"answers: {question}",
        status == 200 and expected in body["answer"] and document in cited,
        f"{body.get('answer', body)} {sorted(cited)}",
    )


def main() -> None:
    """Run every check and print a summary."""
    logging.disable(logging.CRITICAL)
    require_database()
    tests = subprocess.run([sys.executable, "-m", "pytest", "-q"], capture_output=True, text=True)
    check("pytest", tests.returncode == 0, (tests.stdout.strip().splitlines() or ["no output"])[-1])

    ensure_model()
    ingest()
    second = ingest()
    with Session(engine) as session:
        chunks = session.scalar(select(func.count()).select_from(DocumentChunk))
        check(
            "documents are loaded, and a second run changes nothing",
            chunks > 0 and not second.loaded and not second.removed,
            f"{len(second.unchanged)} files, {chunks} sections",
        )
        found, missed = 0, []
        for question, document in SEARCHES:
            passages = search(session, get_embedder(), question, limit=config.ASSISTANT_PASSAGES)
            if document in {passage.path for passage in passages}:
                found += 1
            else:
                missed.append(question)
        check(
            "search finds the right file",
            found == len(SEARCHES),
            f"{found} of {len(SEARCHES)}" + (f", missed: {missed}" if missed else ""),
        )

    client = TestClient(app, raise_server_exceptions=False)
    check_answer(client, "How much is the Growth package?", "6,800", "pricing.md")
    check_answer(
        client, "How long are backups kept?", "30 days", "security-and-data.md"
    )
    status, body = ask(client, "What is the CEO's favourite football team?")
    check(
        "says so when the documents don't have the answer",
        status == 200 and body["answered"] is False and body["sources"] == [],
        body.get("answer", str(body)),
    )

    broken = OllamaEmbedder(base_url="http://127.0.0.1:9", model="none", timeout_seconds=2)
    app.dependency_overrides[get_embedder] = lambda: broken
    status, body = ask(client, "How much is the Growth package?")
    app.dependency_overrides.clear()
    check(
        "clear error when Ollama is down",
        status == 503 and body["error_code"] == "ASSISTANT_UNAVAILABLE",
        f"HTTP {status}",
    )
    with Session(engine) as session:
        statuses = session.scalars(
            select(AssistantAnswer.status).order_by(AssistantAnswer.id.desc()).limit(4)
        ).all()
    check(
        "every question is logged",
        list(reversed(statuses)) == ["answered", "answered", "not_found", "failed"],
        ", ".join(reversed(statuses)),
    )
    finish("Phase 5 works on this machine.")


if __name__ == "__main__":
    main()
