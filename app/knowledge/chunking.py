"""Splits a markdown document into small sections that can be searched one by one."""

import re
from dataclasses import dataclass

CHUNKER_VERSION = "1"
MAX_CHARACTERS = 1200


@dataclass(frozen=True)
class Chunk:
    heading: str
    content: str


def _split_long(text: str) -> list[str]:
    """Split text at blank lines so that each part stays under the limit where possible."""
    parts: list[str] = []
    current = ""
    for paragraph in re.split(r"\n\s*\n", text):
        joined = f"{current}\n\n{paragraph}" if current else paragraph
        if current and len(joined) > MAX_CHARACTERS:
            parts.append(current)
            current = paragraph
        else:
            current = joined
    return [*parts, current] if current else parts


def split_markdown(text: str) -> tuple[str, list[Chunk]]:
    """Return the document title and one chunk per section, or several for a long section."""
    text = text.replace("\r\n", "\n").strip()
    title_match = re.match(r"# (.+)", text)
    if title_match is None:
        raise ValueError("the first line must be a title that starts with '# '")
    title = title_match.group(1).strip()
    chunks: list[Chunk] = []
    for section in re.split(r"(?m)^(?=## )", text[title_match.end():]):
        heading_match = re.match(r"## (.+)", section)
        heading = heading_match.group(1).strip() if heading_match else title
        body = section[heading_match.end():] if heading_match else section
        chunks.extend(Chunk(heading, part) for part in _split_long(body.strip()))
    return title, chunks
