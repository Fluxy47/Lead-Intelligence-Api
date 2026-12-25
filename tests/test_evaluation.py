from pathlib import Path

import pytest

from app.knowledge.chunking import split_markdown
from evaluation.grading import Question, grade, load_questions, matches, recall, reciprocal_rank
from scripts.evaluate import TOKENS_PER_CALL, Pacer

KNOWLEDGE = Path(__file__).resolve().parents[1] / "knowledge"
SECTION = ("pricing.md", "Packages")
OTHER = ("support.md", "Hours")
QUESTION = Question(
    id="q", type="fact", question="?", sections=[SECTION],
    must_include=[r"\$6,800"], must_not_include=["free"],
)
UNKNOWN = Question(id="u", type="none", question="?", answerable=False)


@pytest.fixture(autouse=True)
def clean_tables() -> None:
    """Override conftest's DB-truncating fixture: these tests never touch the database."""


def _sections():
    """Return the text of every section in the knowledge base."""
    return {
        (path.name, chunk.heading): chunk.content
        for path in KNOWLEDGE.glob("*.md")
        if path.name != "README.md"
        for chunk in split_markdown(path.read_text(encoding="utf-8"))[1]
    }


def test_question_set_fits_the_documents():
    sections = _sections()
    questions = load_questions()

    assert 15 <= len(questions) <= 20
    assert len({question.id for question in questions}) == len(questions)
    for question in questions:
        assert question.answerable == bool(question.sections)
        assert set(question.sections) <= set(sections), question.id
        if not question.calculated and not question.not_found_is_ok:
            text = " ".join(sections[section] for section in question.sections)
            for pattern in question.must_include:
                assert matches(pattern, text), (question.id, pattern)


@pytest.mark.parametrize(
    "question, answered, answer, found, cited, cause",
    [
        (QUESTION, True, "It costs $6,800 [1].", [SECTION], [SECTION], "ok"),
        (QUESTION, True, "It costs $9 [1].", [SECTION], [SECTION], "wrong answer"),
        (QUESTION, True, "It costs $9 [1].", [OTHER], [OTHER], "search"),
        (QUESTION, True, "It is free, not $6,800 [1].", [SECTION], [SECTION], "wrong answer"),
        (QUESTION, True, "It costs $6,800 [1].", [OTHER], [OTHER], "wrong source"),
        (QUESTION, False, "", [SECTION], [], "gave up"),
        (QUESTION, False, "", [OTHER], [], "search"),
        (UNKNOWN, False, "", [OTHER], [], "ok"),
        (UNKNOWN, True, "Yes [1].", [OTHER], [OTHER], "should have said it doesn't know"),
    ],
)
def test_grade_names_the_cause(question, answered, answer, found, cited, cause):
    result = grade(question, answered=answered, answer=answer, found=found, cited=cited)

    assert result.cause == cause
    assert result.passed == (cause == "ok")


@pytest.mark.parametrize("answer", ["3 to 5 weeks", "3–5 weeks", "3\u202f\u2011\u202f5\u00a0weeks", "**3 to 5** weeks"])
def test_special_characters_do_not_cause_false_failures(answer):
    assert matches("3 (to|-) 5 weeks", answer)


def test_search_scores():
    question = Question(id="q", type="t", question="?", sections=[SECTION, OTHER])

    assert recall(question, [("x.md", "y"), SECTION]) == 0.5
    assert reciprocal_rank(question, [("x.md", "y"), SECTION]) == 0.5
    assert reciprocal_rank(question, [("x.md", "y")]) == 0.0


def test_pacer_waits_only_when_the_minute_is_full():
    now, sleeps = [0.0], []

    def sleep(seconds):
        """Move the fake clock forward."""
        sleeps.append(seconds)
        now[0] += seconds

    pacer = Pacer(clock=lambda: now[0], sleep=sleep)
    for _ in range(2):
        pacer.wait()
        pacer.add(TOKENS_PER_CALL)
    assert sleeps == []

    pacer.wait()

    assert sleeps == [pytest.approx(60.1)]
