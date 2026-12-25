"""Prepares this PC from nothing: virtual environment, packages, database, then the checks.

Run it with a normal Python 3.11 or newer. Safe to re-run.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def step(title: str, *command: str) -> None:
    """Run one step and stop if it fails."""
    print(f"\n=== {title} ===", flush=True)
    code = subprocess.run(command, cwd=ROOT).returncode
    if code != 0:
        sys.exit(f"\nStopped at: {title}. Paste the output into the chat.")


def main() -> None:
    """Run every step in order."""
    if sys.version_info < (3, 11):
        sys.exit("Use Python 3.11 or newer.")
    if not PYTHON.exists():
        step("Create .venv", sys.executable, "-m", "venv", str(VENV))
    step("Install packages", str(PYTHON), "-m", "pip", "install", "-q",
         "--disable-pip-version-check", "-r", "requirements.txt")
    step("Set up the database", str(PYTHON), "-m", "scripts.setup_local")
    step("Check phases 1 to 3", str(PYTHON), "-m", "scripts.verify_phase3")
    step("Check phase 4", str(PYTHON), "-m", "scripts.verify_phase4")


if __name__ == "__main__":
    main()
