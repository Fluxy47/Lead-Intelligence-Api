"""Checks phase 4: digest, permissions, indexes, backup and pgvector. Uses no Groq calls."""

import json
import subprocess
import sys

import psycopg
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

from scripts import backup
from scripts.checks import check, finish, require_database
from scripts.setup_local import ENV, ENV_ADMIN

MANUAL_COUNTS = """
SELECT (SELECT count(*) FROM leads WHERE received_at >= now() - interval '24 hours'),
       (SELECT count(*) FROM rejected_leads WHERE logged_at >= now() - interval '24 hours'),
       (SELECT count(*) FROM failures WHERE logged_at >= now() - interval '24 hours')
"""
SAMPLE_LEADS = """
INSERT INTO leads (lead_id, request_id, received_at, name, email, message)
SELECT gen_random_uuid(), 'sample', now() - (n || ' minutes')::interval,
       'Sample', 'sample@example.com', repeat('sample text ', 20)
FROM generate_series(1, 100000) n
"""
RECENT_LEADS = "SELECT count(*) FROM leads WHERE received_at >= now() - interval '24 hours'"


def query_plan(connection: psycopg.Connection) -> tuple[str, float]:
    """Run the recent-leads query and return how Postgres found the rows, and the time in ms."""
    row = connection.execute(f"EXPLAIN (ANALYZE, FORMAT JSON) {RECENT_LEADS}").fetchone()
    plan = row[0][0] if not isinstance(row[0], str) else json.loads(row[0])[0]
    text = json.dumps(plan)
    return ("index" if "ix_leads_received_at" in text else "full scan"), plan["Execution Time"]


def check_index() -> None:
    """Compare the query with and without the index on 100,000 rows, then undo everything."""
    url = make_url(dotenv_values(ENV_ADMIN)["TEST_DATABASE_URL"]).set(drivername="postgresql")
    with psycopg.connect(url.render_as_string(hide_password=False)) as connection:
        connection.execute(SAMPLE_LEADS)
        connection.execute("ANALYZE leads")
        method, fast = query_plan(connection)
        connection.execute("DROP INDEX ix_leads_received_at")
        _, slow = query_plan(connection)
        connection.rollback()
    check(
        "date query uses the index",
        method == "index",
        f"100,000 leads: {slow:.1f} ms without index, {fast:.1f} ms with it",
    )


def check_permissions() -> None:
    """Check that the n8n user can read the digest and nothing about customers."""
    password = dotenv_values(ENV).get("N8N_LOGGER_PASSWORD")
    if not password:
        print("[SKIP] n8n permissions (no N8N_LOGGER_PASSWORD in .env)")
        return
    url = backup.admin_url().set(username="n8n_logger", password=password)
    with backup.connect(url) as connection:
        check("n8n user can read the digest",
              connection.execute("SELECT * FROM daily_digest").fetchone() is not None)
        try:
            connection.execute("SELECT * FROM leads")
            check("n8n user can't read customer data", False)
        except psycopg.errors.InsufficientPrivilege:
            check("n8n user can't read customer data", True)


def main() -> None:
    """Run every check and print a summary."""
    require_database()
    tests = subprocess.run([sys.executable, "-m", "pytest", "-q"], capture_output=True, text=True)
    check("pytest", tests.returncode == 0, (tests.stdout.strip().splitlines() or ["no output"])[-1])

    with backup.connect(backup.admin_url()) as connection:
        if connection.execute("SELECT to_regclass('daily_digest')").fetchone()[0] is None:
            sys.exit("STOPPED: The database isn't up to date. Run: python -m scripts.setup_local")
        manual = connection.execute(MANUAL_COUNTS).fetchone()
        digest = connection.execute(
            "SELECT leads, rejected, failures, hot, unscored, average_score, tokens FROM daily_digest"
        ).fetchone()
        check(
            "digest matches a manual count",
            digest[:3] == manual,
            f"{digest[0]} leads, {digest[3]} hot, {digest[4]} unscored, "
            f"average score {digest[5]}, {digest[6]} tokens",
        )
        distance = connection.execute("SELECT '[1,0]'::vector <=> '[0,1]'::vector").fetchone()[0]
        version = connection.execute(
            "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
        ).fetchone()[0]
        check("pgvector works", distance == 1.0, f"version {version}")

    check_permissions()
    check_index()
    check("backup restores to an identical copy", *backup.drill())
    finish("Phase 4 works on this machine. Still to check on the laptop: the digest in n8n and Slack.")


if __name__ == "__main__":
    main()
