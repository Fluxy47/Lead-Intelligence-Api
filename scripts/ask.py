"""Asks the assistant a question and shows what it searched, so you can see how RAG works.

Usage: python -m scripts.ask "How much is the Growth package?"
"""

import logging
import sys

from sqlalchemy.orm import Session

from app.db.session import engine
from app.exceptions import AppError
from app.knowledge.provider import get_embedder
from app.llm.provider import get_llm_client
from app.services.assistant import ask


def main() -> None:
    """Print the passages that were found, then the answer and its sources."""
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    logging.disable(logging.INFO)
    try:
        with Session(engine, expire_on_commit=False) as session:
            result = ask(session, get_embedder(), get_llm_client(), sys.argv[1], "cli")
    except AppError as exc:
        sys.exit(f"{exc.error_code}: {exc.message}")
    print("Passages given to the LLM:")
    for number, passage in enumerate(result.passages, start=1):
        print(f"  [{number}] {passage.path} > {passage.heading}  (score {passage.score:.4f})")
    print(f"\nAnswer: {result.answer}")
    if result.sources:
        print("Sources: " + ", ".join(f"[{n}] {p.path} > {p.heading}" for n, p in result.sources))


if __name__ == "__main__":
    main()
