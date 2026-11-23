import os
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


@pytest.fixture(scope="session", autouse=True)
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
            text("TRUNCATE leads, rejected_leads, failures RESTART IDENTITY")
        )


@pytest.fixture
def client() -> Iterator[TestClient]:
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client