import hashlib
import json
import math
import os
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env.admin")

TEST_DATABASE_URL = os.environ["TEST_DATABASE_URL"]

# Safety guard: tests truncate tables, so they must never touch a real database.
_db_name = make_url(TEST_DATABASE_URL).database or ""
if not _db_name.endswith("_test"):
    raise RuntimeError(f"Refusing to run tests against non-test database {_db_name!r}")

# Must run before anything imports app.config. load_dotenv() never overrides
# variables that are already set, so this beats the value in .env.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["GROQ_API_KEY"] = "test-key-never-sent"
os.environ["REVIEW_TOKEN"] = "test-review-token"


@pytest.fixture(scope="session")
def migrated_database() -> None:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    cfg.attributes["configure_logger"] = False  # don't reset the app's logging
    command.upgrade(cfg, "head")


@pytest.fixture(autouse=True)
def clean_tables(migrated_database: None) -> None:
    from app.db.session import engine

    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE lead_analyses, leads, rejected_leads, failures, "
                "documents, document_chunks, assistant_answers, outreach_drafts RESTART IDENTITY"
            )
        )


class FakeLLM:
    """Stands in for Groq so tests never use the network. Set `error` to simulate an outage."""

    def __init__(self) -> None:
        self.error: Exception | None = None
        self.replies: list[str] = []
        self.calls = 0
        self.messages: list[dict[str, str]] = []

    def complete(self, messages, *, response_format=None, temperature=0.0):
        """Return a fixed valid analysis, or raise the configured error."""
        from app.llm.client import LLMResponse

        self.calls += 1
        self.messages = messages
        if self.error is not None:
            raise self.error
        return LLMResponse(
            content=(
                self.replies.pop(0)
                if self.replies
                else '{"lead_score": 85, "intent": "purchase_inquiry", '
                '"reason": "Clear need.", "recommended_action": "contact_immediately"}'
            ),
            model="fake-model",
            prompt_tokens=100,
            completion_tokens=20,
            latency_seconds=0.25,
            provider_request_id="fake-1",
        )


@pytest.fixture(autouse=True)
def fake_llm() -> Iterator[FakeLLM]:
    """Replace the real LLM client in every test."""
    from app.llm.provider import get_llm_client
    from app.main import app

    fake = FakeLLM()
    app.dependency_overrides[get_llm_client] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_llm_client, None)


class FakeAgentLLM:
    """Stands in for the agent's LLM. Plays back scripted tool calls, texts or errors."""

    def __init__(self) -> None:
        self.script: list = []
        self.requests: list[dict] = []

    def complete(self, messages, *, tools=None, temperature=0.0):
        """Return the next scripted step. A (name, arguments) pair becomes a tool call."""
        from app.llm.client import LLMResponse, ToolCall

        self.requests.append(
            {"messages": list(messages), "tools": [tool["function"]["name"] for tool in tools]}
        )
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        calls = ()
        if isinstance(step, tuple):
            calls = (ToolCall(f"call-{len(self.requests)}", step[0], json.dumps(step[1])),)
        return LLMResponse(
            content="" if calls else step,
            model="fake-model",
            prompt_tokens=500,
            completion_tokens=50,
            latency_seconds=0.1,
            provider_request_id="fake",
            tool_calls=calls,
        )


@pytest.fixture(autouse=True)
def fake_agent() -> Iterator[FakeAgentLLM]:
    """Replace the agent's LLM in every test."""
    from app.llm.provider import get_agent_client
    from app.main import app

    fake = FakeAgentLLM()
    app.dependency_overrides[get_agent_client] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_agent_client, None)


class FakeEmbedder:
    """Stands in for Ollama. Texts that share words get similar vectors."""

    model = "fake-embedder"

    def __init__(self) -> None:
        self.error: Exception | None = None
        self.embedded: list[str] = []

    def _vector(self, text_value: str) -> list[float]:
        """Hash each word to one of 768 positions, then scale the vector to length 1."""
        if self.error is not None:
            raise self.error
        vector = [0.0] * 768
        for word in re.findall(r"[a-z0-9]+", text_value.lower()):
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 768] += 1.0
        length = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / length for value in vector]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed passages."""
        self.embedded.extend(texts)
        return [self._vector(value) for value in texts]

    def embed_query(self, text_value: str) -> list[float]:
        """Embed a question."""
        return self._vector(text_value)


@pytest.fixture(autouse=True)
def fake_embedder() -> Iterator[FakeEmbedder]:
    """Replace the real embedder in every test."""
    from app.knowledge.provider import get_embedder
    from app.main import app

    fake = FakeEmbedder()
    app.dependency_overrides[get_embedder] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_embedder, None)


@pytest.fixture
def client() -> Iterator[TestClient]:
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client