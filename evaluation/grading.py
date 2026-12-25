"""Decides whether an answer is right, and if not, which part of the system failed."""

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

QUESTIONS_FILE = Path(__file__).with_name("questions.json")


@dataclass(frozen=True)
class Question:
    id: str
    type: str
    question: str
    answerable: bool = True
    sections: list[tuple[str, str]] = field(default_factory=list)
    must_include: list[str] = field(default_factory=list)
    must_not_include: list[str] = field(default_factory=list)
    not_found_is_ok: bool = False
    calculated: bool = False
    holdout: bool = False


@dataclass(frozen=True)
class Grade:
    passed: bool
    cause: str
    detail: str = ""


def load_questions() -> list[Question]:
    """Read the test set."""
    rows = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    return [
        Question(**{**row, "sections": [tuple(pair) for pair in row.get("sections", [])]})
        for row in rows
    ]


def normalize(text: str) -> str:
    """Make special spaces, dashes and quotes plain, so they can't cause a false failure."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", text)
    text = text.replace("\u2019", "'").replace("**", "")
    text = re.sub(r"\s*-\s*(?=\d)", " - ", text)
    return re.sub(r"\s+", " ", text)


def matches(pattern: str, text: str) -> bool:
    """Search for a pattern, ignoring upper and lower case."""
    return re.search(pattern, normalize(text), re.IGNORECASE) is not None


def recall(question: Question, found: list[tuple[str, str]]) -> float:
    """Return the share of needed sections that the search found."""
    needed = set(question.sections)
    return len(needed & set(found)) / len(needed)


def reciprocal_rank(question: Question, found: list[tuple[str, str]]) -> float:
    """Return 1 for a needed section in first place, 1/2 for second place, and so on."""
    ranks = [rank for rank, section in enumerate(found, start=1) if section in question.sections]
    return 1 / ranks[0] if ranks else 0.0


def grade(
    question: Question,
    *,
    answered: bool,
    answer: str,
    found: list[tuple[str, str]],
    cited: list[tuple[str, str]],
) -> Grade:
    """Compare one answer with the expected facts and sources."""
    forbidden = [p for p in question.must_not_include if matches(p, answer)]
    if forbidden:
        return Grade(False, "wrong answer", f"contains {forbidden}")
    if not question.answerable:
        if answered:
            return Grade(False, "should have said it doesn't know")
        return Grade(True, "ok")
    if not answered:
        if question.not_found_is_ok:
            return Grade(True, "ok")
        missing = [section for section in question.sections if section not in found]
        if missing:
            return Grade(False, "search", f"not found: {missing}")
        return Grade(False, "gave up", "the passages had the answer")
    absent = [p for p in question.must_include if not matches(p, answer)]
    if absent:
        missing = [section for section in question.sections if section not in found]
        if missing:
            return Grade(False, "search", f"not found: {missing}")
        return Grade(False, "wrong answer", f"missing {absent}")
    if not set(cited) & set(question.sections):
        return Grade(False, "wrong source", f"cited {cited}")
    return Grade(True, "ok")
