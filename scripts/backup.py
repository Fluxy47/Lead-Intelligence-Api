"""Backs up the database, and proves the backup can be restored.

Usage: python -m scripts.backup save | drill
"""

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg import sql
from sqlalchemy.engine import URL, make_url

from scripts.local_db import binary

ROOT = Path(__file__).resolve().parents[1]
BACKUPS = ROOT / "backups"
RESTORE_DATABASE = "lead_intelligence_restore_drill"


def admin_url() -> URL:
    """Return the admin connection settings."""
    url = dotenv_values(ROOT / ".env.admin")["MIGRATIONS_DATABASE_URL"]
    return make_url(url).set(drivername="postgresql")


def connect(url: URL) -> psycopg.Connection:
    """Open an admin connection."""
    return psycopg.connect(url.render_as_string(hide_password=False), autocommit=True)


def run_tool(name: str, url: URL, *arguments: str) -> None:
    """Run a Postgres program against a database."""
    command = [
        binary(name), "-h", url.host, "-p", str(url.port or 5432), "-U", url.username,
        "-d", url.database, *arguments,
    ]
    result = subprocess.run(command, env={**os.environ, "PGPASSWORD": url.password})
    if result.returncode != 0:
        sys.exit(f"\nSTOPPED: {name} failed. Read the error above.")


def save() -> Path:
    """Write a compressed backup file and return its path."""
    BACKUPS.mkdir(exist_ok=True)
    path = BACKUPS / f"leads_{datetime.now():%Y%m%d_%H%M%S}.dump"
    run_tool("pg_dump", admin_url(), "--format=custom", f"--file={path}")
    return path


def fingerprint(connection: psycopg.Connection) -> dict[str, tuple[int, str | None]]:
    """Return the row count and a content checksum of every table."""
    tables = connection.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
    ).fetchall()
    query = "SELECT count(*), md5(string_agg(t::text, '|' ORDER BY t::text)) FROM {} t"
    return {
        name: connection.execute(sql.SQL(query).format(sql.Identifier(name))).fetchone()
        for (name,) in tables
    }


def drill() -> tuple[bool, str]:
    """Back up, restore into a separate database, compare every row, then remove the copy."""
    source = admin_url()
    target = source.set(database=RESTORE_DATABASE)
    maintenance = source.set(database="postgres")
    drop = sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(RESTORE_DATABASE))
    with connect(source) as connection:
        before = fingerprint(connection)
    path = save()
    with connect(maintenance) as connection:
        connection.execute(drop)
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(RESTORE_DATABASE)))
    run_tool("pg_restore", target, "--exit-on-error", str(path))
    with connect(target) as connection:
        after = fingerprint(connection)
    with connect(maintenance) as connection:
        connection.execute(drop)
    rows = sum(count for count, _ in after.values())
    return before == after, f"{len(after)} tables, {rows} rows compared, file {path.name}"


def main() -> None:
    """Read the command and run it."""
    match sys.argv[1:]:
        case ["save"]:
            print(f"  Saved {save()}")
        case ["drill"]:
            passed, detail = drill()
            print(f"  {'Restore matches' if passed else 'RESTORE DIFFERS'}: {detail}")
            sys.exit(0 if passed else 1)
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
