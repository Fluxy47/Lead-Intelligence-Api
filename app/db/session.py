"""The database connection pool and one session per request."""

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import DATABASE_URL

# One engine per process; it owns the connection pool.
# pool_pre_ping: test a pooled connection before use, so a restarted DB
#   doesn't leave dead connections that fail the next request.
# hide_parameters: keep bound values (lead PII) out of exception text and logs.
engine = create_engine(DATABASE_URL, pool_pre_ping=True, hide_parameters=True)

# expire_on_commit=False: objects stay readable after commit without a re-query.
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed.

    Uncommitted work is rolled back when the session closes.
    """
    with SessionLocal() as session:
        yield session