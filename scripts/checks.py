"""Prints and counts the results of the verify scripts."""

import sys

from sqlalchemy.exc import OperationalError

from app.db.session import engine

results: list[bool] = []


def check(name: str, passed: bool, detail: str = "") -> None:
    """Record and print one check."""
    results.append(passed)
    print(f"[{'PASS' if passed else 'FAIL'}] {name}{'  ->  ' + detail if detail else ''}")


def require_database() -> None:
    """Stop with a clear message if Postgres isn't running."""
    try:
        engine.connect().close()
    except OperationalError:
        sys.exit("STOPPED: Postgres isn't reachable. Run: python -m scripts.local_db start")


def finish(message: str) -> None:
    """Print the total, and exit with an error if any check failed."""
    print(f"\n{sum(results)} of {len(results)} checks passed.")
    if not all(results):
        sys.exit("Something needs fixing. Paste this whole output into the chat.")
    print(message)
