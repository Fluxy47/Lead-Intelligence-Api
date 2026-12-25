"""Asks for the Groq API key, checks it with Groq, and saves it in .env.

Usage: python -m scripts.groq_key
"""

import getpass
import re
import sys
from pathlib import Path

import httpx
from dotenv import dotenv_values

ENV = Path(__file__).resolve().parents[1] / ".env"
MODELS_URL = "https://api.groq.com/openai/v1/models"


def clean(raw: str) -> str:
    """Remove spaces and collapse a key that was pasted several times."""
    text = "".join(raw.split())
    parts = [part for part in text.split("gsk_") if part]
    if text.startswith("gsk_") and len(parts) > 1 and len(set(parts)) == 1:
        print(f"  The key was pasted {len(parts)} times. Using it once.")
        return f"gsk_{parts[0]}"
    return text


def problem_with(key: str, url: str = MODELS_URL) -> str | None:
    """Return what is wrong with a key, or None if Groq accepts it."""
    if not re.fullmatch(r"gsk_[A-Za-z0-9]{20,100}", key):
        return f"that isn't one complete Groq key ({len(key)} characters received, about 56 expected)"
    try:
        response = httpx.get(url, headers={"Authorization": f"Bearer {key}"}, timeout=15)
    except httpx.HTTPError as exc:
        return f"Groq could not be reached ({type(exc).__name__}). Check your internet connection"
    if response.status_code == 200:
        return None
    return f"Groq refused it: HTTP {response.status_code} {response.text[:200]}"


def ask() -> str:
    """Ask until Groq accepts the key, at most five times."""
    print("  Paste your Groq API key ONCE, then press Enter. Nothing shows while you paste.")
    for _ in range(5):
        key = clean(getpass.getpass("  Key: "))
        print(f"  Received {len(key)} characters. Checking with Groq...")
        problem = problem_with(key)
        if problem is None:
            print("  Groq accepted the key.")
            return key
        print(f"  Not saved: {problem}. Try again.")
    sys.exit("\nSTOPPED: No working key after five tries.")


def save(key: str) -> None:
    """Replace the key line in .env, or add it if there is none."""
    text = ENV.read_text(encoding="utf-8")
    line = f"GROQ_API_KEY={key}"
    changed, count = re.subn(r"(?m)^\s*GROQ_API_KEY\s*=.*$", line, text)
    ENV.write_text(changed if count else f"{text.rstrip()}\n\n{line}\n", encoding="utf-8")
    print("  Saved in .env")


def ensure() -> None:
    """Repair a repeated key in .env, and ask for a new one if it still doesn't work."""
    stored = dotenv_values(ENV).get("GROQ_API_KEY") or ""
    key = clean(stored)
    problem = problem_with(key)
    if problem:
        print(f"  The key in .env doesn't work: {problem}.")
        key = ask()
    if key != stored:
        save(key)
    else:
        print("  Groq key works")


if __name__ == "__main__":
    ensure()
