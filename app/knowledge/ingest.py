"""Loads documents into the database: split, embed, store."""

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import Document, DocumentChunk
from app.knowledge.chunking import CHUNKER_VERSION, split_markdown
from app.knowledge.search import Embedder

IGNORED = {"README.md"}


@dataclass
class IngestReport:
    loaded: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    chunks: int = 0


def _fingerprint(text: str, model: str) -> str:
    """Return a hash that changes when the text, the splitting or the model changes."""
    return hashlib.sha256(f"{CHUNKER_VERSION}\n{model}\n{text}".encode()).hexdigest()


def ingest_folder(session: Session, embedder: Embedder, folder: Path) -> IngestReport:
    """Bring the database in line with the folder. Unchanged files are skipped."""
    report = IngestReport()
    stored = {document.path: document for document in session.scalars(select(Document))}
    files = {path.name: path for path in sorted(folder.glob("*.md")) if path.name not in IGNORED}

    for name, path in files.items():
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        content_hash = _fingerprint(text, embedder.model)
        if name in stored and stored[name].content_hash == content_hash:
            report.unchanged.append(name)
            continue
        try:
            title, chunks = split_markdown(text)
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from exc
        vectors = embedder.embed_documents(
            [f"{title} > {chunk.heading}\n{chunk.content}" for chunk in chunks]
        )
        session.execute(delete(Document).where(Document.path == name))
        session.add(
            Document(
                path=name,
                title=title,
                content_hash=content_hash,
                embedding_model=embedder.model,
                chunks=[
                    DocumentChunk(
                        position=position,
                        heading=chunk.heading,
                        content=chunk.content,
                        embedding=vector,
                    )
                    for position, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
                ],
            )
        )
        session.commit()
        report.loaded.append(name)
        report.chunks += len(chunks)

    report.removed = sorted(set(stored) - set(files))
    if report.removed:
        session.execute(delete(Document).where(Document.path.in_(report.removed)))
        session.commit()
    return report
