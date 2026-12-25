"""Runs Postgres 16 with pgvector as a normal program, for PCs that can't run Docker.

The programs come from conda-forge and are installed on first use, outside the project folder.

Usage: python -m scripts.local_db start | stop | status | sql "SELECT ..."
"""

import hashlib
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = os.name == "nt"
BASE = Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local" / "share") / "lead-intelligence"
PROGRAMS = BASE / "postgres"
BIN = PROGRAMS / "Library" / "bin" if WINDOWS else PROGRAMS / "bin"
INSTALLED = PROGRAMS / "installed.txt"
DATA = BASE / "data"
OLD_DATA = BASE / "pgdata"
LOG = BASE / "postgres-server.log"
PORT = 5432
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

PACKAGES = ["postgresql=16.15", "pgvector=0.8.6" if WINDOWS else "pgvector"]
INSTALLER = "https://github.com/mamba-org/micromamba-releases/releases/download/2.10.0-0/micromamba-"
INSTALLER_FILE, INSTALLER_SHA256 = (
    ("win-64.exe", "f8b4284bd4eb1134122eaf93b3ea6c7be567e596de5829e1a6f478e34e41974a")
    if WINDOWS
    else ("linux-64", "443d1d661dae658b6759b11202ab3f914678e4a0fff571d27c0d574182d1b520")
)


def install() -> None:
    """Download Postgres and pgvector once, checking the installer before running it."""
    if INSTALLED.exists() and INSTALLED.read_text() == " ".join(PACKAGES):
        return
    print("  Downloading Postgres with pgvector. This happens once and can take a few minutes...")
    BASE.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(PROGRAMS, ignore_errors=True)
    with tempfile.TemporaryDirectory(dir=BASE, ignore_cleanup_errors=True) as folder:
        installer = Path(folder) / "micromamba.exe"
        try:
            response = httpx.get(INSTALLER + INSTALLER_FILE, follow_redirects=True, timeout=120)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            sys.exit(f"\nSTOPPED: The download failed ({type(exc).__name__}). Run the command again.")
        if hashlib.sha256(response.content).hexdigest() != INSTALLER_SHA256:
            sys.exit("\nSTOPPED: The downloaded installer is not the expected file. Nothing was run.")
        installer.write_bytes(response.content)
        installer.chmod(0o755)
        result = subprocess.run(
            [
                str(installer), "create", "--yes", "--no-rc", "--always-copy",
                "--root-prefix", str(Path(folder) / "m"), "--prefix", str(PROGRAMS),
                "--override-channels", "--channel", "conda-forge", *PACKAGES,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    if result.returncode != 0:
        sys.exit(f"{result.stdout[-2500:]}\nSTOPPED: Postgres could not be installed. See the error above.")
    INSTALLED.write_text(" ".join(PACKAGES))
    print("  Postgres installed")


def binary(name: str) -> str:
    """Return the path of a Postgres program, installing Postgres if needed."""
    install()
    return str(BIN / (f"{name}.exe" if WINDOWS else name))


def stop_old_server() -> None:
    """Stop the first version of the local server, whose pgvector crashes on older processors."""
    package = find_spec("pixeltable_pgserver")
    if package is None or not (OLD_DATA / "postmaster.pid").exists():
        return
    program = Path(package.origin).parent / "pginstall" / "bin" / ("pg_ctl.exe" if WINDOWS else "pg_ctl")
    result = subprocess.run(
        [str(program), "-D", str(OLD_DATA), "-m", "fast", "-w", "stop"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=HIDDEN,
    )
    if result.returncode == 0:
        print("  Stopped the old Postgres. The new one starts with an empty database")


def is_running() -> bool:
    """Check whether our own server is running."""
    if not (DATA / "PG_VERSION").exists():
        return False
    command = [binary("pg_ctl"), "-D", str(DATA), "status"]
    return subprocess.run(command, stdout=subprocess.DEVNULL, creationflags=HIDDEN).returncode == 0


def port_in_use() -> bool:
    """Check whether something already listens on the Postgres port."""
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", PORT)) == 0


def create(password: str) -> None:
    """Create an empty password-protected server owned by lead_admin."""
    BASE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BASE) as folder:
        password_file = Path(folder) / "password"
        password_file.write_text(password, encoding="ascii")
        result = subprocess.run(
            [
                binary("initdb"), "-D", str(DATA), "-U", "lead_admin", "-E", "UTF8",
                "--locale=C", "-A", "scram-sha-256", f"--pwfile={password_file}",
            ],
            stdout=subprocess.DEVNULL,
        )
    if result.returncode != 0:
        sys.exit("\nSTOPPED: Postgres could not create its data folder. Read the error above.")


def start() -> None:
    """Start the server, creating it on first use."""
    if is_running():
        print("  Postgres is already running")
        return
    install()
    stop_old_server()
    if port_in_use():
        sys.exit(f"\nSTOPPED: Another program is using port {PORT}. Close it and try again.")
    if not (DATA / "PG_VERSION").exists():
        create(dotenv_values(ROOT / ".env.postgres")["POSTGRES_PASSWORD"])
    options = f"-p {PORT} -h 127.0.0.1"
    if not WINDOWS:
        options += f" -k {BASE}"
    result = subprocess.run(
        [binary("pg_ctl"), "-D", str(DATA), "-l", str(LOG), "-o", options, "-w", "start"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=HIDDEN,
    )
    if result.returncode != 0:
        log = LOG.read_text(encoding="utf-8", errors="replace") if LOG.exists() else "no log"
        sys.exit(f"\nSTOPPED: Postgres did not start. Last log lines:\n{log[-1500:]}")
    print("  Postgres started")


def stop() -> None:
    """Stop the server. The data stays on disk."""
    if not is_running():
        print("  Postgres is not running")
        return
    subprocess.run(
        [binary("pg_ctl"), "-D", str(DATA), "-m", "fast", "-w", "stop"],
        stdout=subprocess.DEVNULL,
        creationflags=HIDDEN,
        check=True,
    )
    print("  Postgres stopped")


def run_sql(query: str) -> None:
    """Run a query as the admin and print the result."""
    password = dotenv_values(ROOT / ".env.postgres")["POSTGRES_PASSWORD"]
    command = [
        binary("psql"), "-h", "127.0.0.1", "-p", str(PORT), "-U", "lead_admin",
        "-d", "lead_intelligence", "-P", "pager=off", "-c", query,
    ]
    sys.exit(subprocess.run(command, env={**os.environ, "PGPASSWORD": password}).returncode)


def main() -> None:
    """Read the command and run it."""
    match sys.argv[1:]:
        case ["start"]:
            start()
        case ["stop"]:
            stop()
        case ["status"]:
            print("  running" if is_running() else "  stopped")
        case ["sql", query]:
            run_sql(query)
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
