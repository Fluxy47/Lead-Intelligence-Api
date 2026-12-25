"""Loads the files in knowledge/ into the database. Unchanged files are skipped.

Usage: python -m scripts.ingest_docs
"""

import sys
from pathlib import Path

import httpx
from dotenv import dotenv_values
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import config
from app.knowledge.embeddings import EmbeddingError
from app.knowledge.ingest import IngestReport, ingest_folder
from app.knowledge.provider import get_embedder

ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE = ROOT / "knowledge"


def ensure_model() -> None:
    """Check that Ollama runs, and download the embedding model on first use."""
    try:
        response = httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=10)
        response.raise_for_status()
    except httpx.HTTPError:
        sys.exit(
            f"\nSTOPPED: Ollama isn't answering at {config.OLLAMA_URL}. "
            "Open the Ollama app, wait a few seconds, then run this again."
        )
    if config.EMBEDDING_MODEL in {model["name"] for model in response.json()["models"]}:
        return
    print(f"  Downloading {config.EMBEDDING_MODEL} (about 274 MB, only once)...")
    try:
        pulled = httpx.post(
            f"{config.OLLAMA_URL}/api/pull",
            json={"model": config.EMBEDDING_MODEL, "stream": False},
            timeout=None,
        )
    except httpx.HTTPError as exc:
        sys.exit(f"\nSTOPPED: The download failed ({type(exc).__name__}). Run this again.")
    if not pulled.is_success:
        sys.exit(f"\nSTOPPED: Ollama could not download the model: {pulled.text[:300]}")


def ingest() -> IngestReport:
    """Load the documents as the admin, because the API may only read them."""
    engine = create_engine(dotenv_values(ROOT / ".env.admin")["MIGRATIONS_DATABASE_URL"])
    try:
        with Session(engine) as session:
            return ingest_folder(session, get_embedder(), KNOWLEDGE)
    except (EmbeddingError, ValueError) as exc:
        sys.exit(f"\nSTOPPED: {exc}")
    finally:
        engine.dispose()


def main() -> None:
    """Load everything and print what changed."""
    ensure_model()
    report = ingest()
    print(f"  Loaded: {', '.join(report.loaded) or 'nothing new'} ({report.chunks} sections)")
    print(f"  Unchanged: {len(report.unchanged)} files")
    if report.removed:
        print(f"  Removed: {', '.join(report.removed)}")


if __name__ == "__main__":
    main()
