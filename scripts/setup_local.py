"""One-time local setup: settings files, Postgres container, tables, users and test database.

Safe to re-run. Existing settings files are kept.
"""

import getpass
import secrets
import subprocess
import sys
import time
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg import sql
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env"
ENV_ADMIN = ROOT / ".env.admin"
ENV_POSTGRES = ROOT / ".env.postgres"


def stop(message: str) -> None:
    """Print a clear reason and exit."""
    sys.exit(f"\nSTOPPED: {message}")


def run(*command: str, hint: str) -> None:
    """Run a command and stop with a hint if it fails."""
    try:
        result = subprocess.run(command, cwd=ROOT)
    except FileNotFoundError:
        stop(hint)
    if result.returncode != 0:
        stop(hint)


def write_from_example(target: Path, replacements: list[tuple[str, str]]) -> None:
    """Create a settings file from its .example file, replacing each placeholder once."""
    text = (ROOT / f"{target.name}.example").read_text(encoding="utf-8")
    for old, new in replacements:
        if old not in text:
            stop(f"{target.name}.example has no {old!r}. Run: git checkout -- {target.name}.example")
        text = text.replace(old, new, 1)
    target.write_text(text, encoding="utf-8")
    print(f"  created {target.name}")


def ask_groq_key() -> str:
    """Ask for the Groq key without showing it on screen."""
    key = getpass.getpass("  Paste your Groq API key (hidden), then press Enter: ").strip()
    if not key.startswith("gsk_"):
        stop("That doesn't look like a Groq key. It should start with gsk_. Run this script again.")
    return key


def create_settings() -> None:
    """Create the three settings files that are missing."""
    if ENV_POSTGRES.exists():
        print("  kept .env.postgres")
    else:
        write_from_example(ENV_POSTGRES, [("<paste generated value>", secrets.token_hex(24))])

    admin_password = dotenv_values(ENV_POSTGRES)["POSTGRES_PASSWORD"]
    if ENV_ADMIN.exists():
        print("  kept .env.admin")
    else:
        write_from_example(ENV_ADMIN, [("<changeme>", admin_password)] * 2)

    if ENV.exists():
        print("  kept .env")
    else:
        key = ask_groq_key()
        write_from_example(
            ENV,
            [("<changeme>", secrets.token_hex(24)) for _ in range(3)]
            + [("<paste your Groq key>", key)],
        )


def wait_for_database(url: str) -> psycopg.Connection:
    """Connect as admin, waiting while the container starts."""
    deadline = time.monotonic() + 90
    while True:
        try:
            return psycopg.connect(url, autocommit=True)
        except psycopg.OperationalError as exc:
            if "password authentication failed" in str(exc):
                stop(
                    "Postgres refused the admin password. A leads_postgres database already exists "
                    "with a different password. Put the old password in .env.postgres and .env.admin."
                )
            if time.monotonic() > deadline:
                stop(f"Postgres did not start in 90 seconds: {exc}")
            time.sleep(2)


def ensure_role(connection: psycopg.Connection, name: str, password: str) -> None:
    """Create a login role, or update its password if it exists."""
    exists = connection.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)).fetchone()
    action = "ALTER" if exists else "CREATE"
    connection.execute(
        sql.SQL("{} ROLE {} LOGIN PASSWORD {}").format(
            sql.SQL(action), sql.Identifier(name), sql.Literal(password)
        )
    )


def ensure_database(connection: psycopg.Connection, name: str) -> None:
    """Create a database if it is missing."""
    if not connection.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))


def main() -> None:
    """Run every setup step in order."""
    print("1. Settings files")
    create_settings()
    env = dotenv_values(ENV)
    admin = dotenv_values(ENV_ADMIN)

    print("2. Postgres container (n8n is not started)")
    run("docker", "info", "--format", "Docker {{.ServerVersion}}",
        hint="Docker isn't running. Open Docker Desktop, wait until it says running, then try again.")
    run("docker", "volume", "create", "n8n_data", hint="Docker could not create a volume.")
    run("docker", "compose", "up", "-d", "postgres",
        hint="Docker could not start Postgres. Read the Docker error above.")

    print("3. Tables, users and test database")
    admin_url = make_url(admin["MIGRATIONS_DATABASE_URL"]).set(drivername="postgresql")
    with wait_for_database(admin_url.render_as_string(hide_password=False)) as connection:
        run(sys.executable, "-m", "alembic", "upgrade", "head", hint="The migration failed.")
        ensure_role(connection, "lead_api", make_url(env["DATABASE_URL"]).password)
        if env.get("N8N_LOGGER_PASSWORD"):
            ensure_role(connection, "n8n_logger", env["N8N_LOGGER_PASSWORD"])
        connection.execute((ROOT / "sql" / "grants.sql").read_text(encoding="utf-8"))
        ensure_database(connection, make_url(admin["TEST_DATABASE_URL"]).database)

    print("\nDONE. Next: python -m scripts.verify_phase3")


if __name__ == "__main__":
    main()
