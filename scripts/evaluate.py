"""Runs the test questions, prints the pass rate, and saves the result.

Usage:
  python -m scripts.evaluate search              compare the search methods, no Groq calls
  python -m scripts.evaluate answers "baseline"  ask all questions, about 20 + 16 Groq calls
"""

import json
import logging
import sys
import time
from collections import Counter, deque
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app import config
from app.db.session import engine
from app.exceptions import AppError
from app.knowledge.answerer import PROMPT_VERSION
from app.knowledge.embeddings import EmbeddingError
from app.knowledge.provider import get_embedder
from app.knowledge.search import search
from app.llm.client import LLMClient
from app.llm.exceptions import LLMAnalysisFailedError
from app.llm.provider import get_llm_client
from app.llm.retry import RetryPolicy, run_with_retry
from app.services.assistant import AssistantResult, ask
from evaluation.grading import Grade, Question, grade, load_questions, recall, reciprocal_rank
from evaluation.judge import judge
from scripts.checks import require_database

RESULTS = Path(__file__).resolve().parents[1] / "evaluation" / "results"
HISTORY = RESULTS / "history.md"
JUDGE_MODEL = "openai/gpt-oss-20b"
TOKENS_PER_MINUTE = 7000
TOKENS_PER_CALL = 2500


class Pacer:
    """Keeps one model under its tokens-per-minute limit."""

    def __init__(self, clock=time.monotonic, sleep=time.sleep) -> None:
        self._used: deque[tuple[float, int]] = deque()
        self._clock = clock
        self._sleep = sleep

    def wait(self) -> None:
        """Sleep until the next call fits into the last 60 seconds."""
        while True:
            now = self._clock()
            while self._used and now - self._used[0][0] >= 60:
                self._used.popleft()
            if not self._used or sum(n for _, n in self._used) + TOKENS_PER_CALL <= TOKENS_PER_MINUTE:
                return
            self._sleep(60 - (now - self._used[0][0]) + 0.1)

    def add(self, tokens: int) -> None:
        """Record the tokens of a finished call."""
        self._used.append((self._clock(), tokens))


@dataclass
class Row:
    id: str
    type: str
    holdout: bool
    question: str
    status: str
    cause: str
    detail: str
    answer: str
    found: list[tuple[str, str]]
    cited: list[tuple[str, str]]
    supported: bool | None = None
    judge_note: str = ""
    seconds: float = 0.0


def compare_search() -> None:
    """Print how often each search method finds the needed sections."""
    questions = [q for q in load_questions() if q.sections]
    print(f"Search only, {len(questions)} questions, best {config.ASSISTANT_PASSAGES} passages\n")
    print(f"{'method':<10}{'needed sections found':>24}{'average rank score':>22}")
    with Session(engine) as session:
        for mode in ("keyword", "vector", "hybrid"):
            recalls, ranks, incomplete = [], [], []
            for question in questions:
                passages = search(
                    session, get_embedder(), question.question,
                    limit=config.ASSISTANT_PASSAGES, mode=mode,
                )
                found = [(p.path, p.heading) for p in passages]
                recalls.append(recall(question, found))
                ranks.append(reciprocal_rank(question, found))
                if recalls[-1] < 1:
                    incomplete.append("(held out)" if question.holdout else question.id)
            print(
                f"{mode:<10}{sum(recalls) / len(recalls):>23.0%} {sum(ranks) / len(ranks):>21.2f}"
                f"   {'incomplete: ' + ', '.join(incomplete) if incomplete else ''}"
            )


def ask_once(session: Session, question: Question, pacer: Pacer) -> AssistantResult | None:
    """Ask the assistant. After an outage wait and try once more, then return None."""
    for attempt in range(2):
        pacer.wait()
        try:
            result = ask(
                session, get_embedder(), get_llm_client(), question.question, f"eval-{question.id}"
            )
            pacer.add(result.tokens or TOKENS_PER_CALL)
            return result
        except AppError:
            pacer.add(TOKENS_PER_CALL)
            if attempt == 0:
                time.sleep(30)
    return None


def check_support(client: LLMClient, question: Question, result: AssistantResult, pacer: Pacer):
    """Let the judge model check the answer. Returns the verdict and a note."""
    pacer.wait()
    try:
        (verdict, response), _ = run_with_retry(
            lambda feedback: judge(
                client, question.question, result.answer, [p for _, p in result.sources], feedback
            ),
            RetryPolicy(deadline_seconds=60),
        )
    except LLMAnalysisFailedError as exc:
        pacer.add(TOKENS_PER_CALL)
        return None, f"judge failed: {type(exc.last_error).__name__}"
    pacer.add((response.prompt_tokens or 0) + (response.completion_tokens or 0))
    return verdict.supported, verdict.problem


def run_question(session: Session, judge_client: LLMClient, question: Question, pacers) -> Row:
    """Ask, grade and judge one question."""
    started = time.monotonic()
    result = ask_once(session, question, pacers[0])
    row = Row(question.id, question.type, question.holdout, question.question,
              "error", "no answer from the system", "", "", [], [])
    if result is None:
        return row
    row.seconds = round(time.monotonic() - started, 1)
    row.found = [(p.path, p.heading) for p in result.passages]
    row.cited = [(p.path, p.heading) for _, p in result.sources]
    row.answer = result.answer
    outcome: Grade = grade(
        question, answered=result.answered, answer=result.answer, found=row.found, cited=row.cited
    )
    row.status = "pass" if outcome.passed else "fail"
    row.cause, row.detail = outcome.cause, outcome.detail
    if result.answered:
        row.supported, row.judge_note = check_support(judge_client, question, result, pacers[1])
    return row


def rate(rows: list[Row]) -> str:
    """Return passes and total as text."""
    return f"{sum(row.status == 'pass' for row in rows)}/{len(rows)}"


def previous_run() -> dict[str, str]:
    """Return the status of each question in the last saved run."""
    files = sorted(RESULTS.glob("*.json"))
    if not files:
        return {}
    return {row["id"]: row["status"] for row in json.loads(files[-1].read_text("utf-8"))["rows"]}


def save(rows: list[Row], label: str) -> Path:
    """Write the full result and add a line to the history."""
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{datetime.now():%Y-%m-%d_%H%M%S}.json"
    judged = [row for row in rows if row.supported is not None]
    settings = {
        "label": label,
        "model": config.GROQ_MODEL,
        "judge_model": JUDGE_MODEL,
        "embedding_model": config.EMBEDDING_MODEL,
        "prompt_version": PROMPT_VERSION,
        "passages": config.ASSISTANT_PASSAGES,
    }
    path.write_text(
        json.dumps({"settings": settings, "rows": [asdict(row) for row in rows]}, indent=2,
                   ensure_ascii=False),
        encoding="utf-8",
    )
    if not HISTORY.exists():
        HISTORY.write_text(
            "# Evaluation history\n\n"
            "| Run | Change | Prompt | Passages | All | Tuning set | Held out | Supported |\n"
            "| --- | --- | --- | --- | --- | --- | --- | --- |\n",
            encoding="utf-8",
        )
    with HISTORY.open("a", encoding="utf-8") as history:
        history.write(
            f"| {path.stem} | {label.replace('|', '/')} | {PROMPT_VERSION} "
            f"| {config.ASSISTANT_PASSAGES} | {rate(rows)} "
            f"| {rate([r for r in rows if not r.holdout])} | {rate([r for r in rows if r.holdout])} "
            f"| {sum(bool(r.supported) for r in judged)}/{len(judged)} |\n"
        )
    return path


def report(rows: list[Row], before: dict[str, str]) -> None:
    """Print the summary. Failed held-out questions are only counted, not shown."""
    tuning = [row for row in rows if not row.holdout]
    held_out = [row for row in rows if row.holdout]
    judged = [row for row in rows if row.supported is not None]
    print(f"\nPass rate: {rate(rows)}   (tuning set {rate(tuning)}, held out {rate(held_out)})")
    print(f"Supported by the cited passages, says the judge: "
          f"{sum(bool(row.supported) for row in judged)}/{len(judged)}")
    errors = [row.id for row in rows if row.status == "error"]
    if errors:
        print(f"No answer because Groq or Ollama failed: {errors}. Run again before trusting the rate.")
    failed = [row for row in tuning if row.status == "fail"]
    if failed:
        print(f"\nCauses: {dict(Counter(row.cause for row in failed))}")
    for row in failed:
        print(f"\nFAILED {row.id} ({row.type}): {row.cause}. {row.detail}")
        print(f"  Q: {row.question}\n  A: {row.answer}")
        print(f"  Passages: {[' > '.join(section) for section in row.found]}")
    for row in tuning:
        if row.status == "pass" and row.supported is False:
            print(f"\nCHECK BY HAND {row.id}: passed, but the judge disagrees: {row.judge_note}")
            print(f"  Q: {row.question}\n  A: {row.answer}")
    fixed = [r.id for r in rows if r.status == "pass" and before.get(r.id) == "fail"]
    broken = [r.id for r in rows if r.status == "fail" and before.get(r.id) == "pass"]
    if before:
        print(f"\nCompared with the last run: fixed {fixed or 'none'}, newly broken {broken or 'none'}")


def evaluate_answers(label: str) -> None:
    """Run every question, print the report and save it."""
    questions = load_questions()
    before = previous_run()
    judge_client = LLMClient(
        api_key=config.GROQ_API_KEY,
        model=JUDGE_MODEL,
        api_url=config.LLM_API_URL,
        timeout_seconds=30,
        max_completion_tokens=2048,
    )
    pacers = (Pacer(), Pacer())
    print(f"Asking {len(questions)} questions. It pauses to stay under Groq's limits.")
    rows = []
    with Session(engine, expire_on_commit=False) as session:
        for number, question in enumerate(questions, start=1):
            rows.append(run_question(session, judge_client, question, pacers))
            shown = "done" if question.holdout else rows[-1].status
            print(f"  {number:>2}/{len(questions)} {question.id:<22} {shown}", flush=True)
    judge_client.close()
    report(rows, before)
    print(f"\nSaved to {save(rows, label).relative_to(RESULTS.parents[1])}")


def main() -> None:
    """Read the command and run it."""
    logging.disable(logging.CRITICAL)
    require_database()
    try:
        match sys.argv[1:]:
            case ["search"]:
                compare_search()
            case ["answers", label]:
                evaluate_answers(label)
            case _:
                sys.exit(__doc__)
    except EmbeddingError as exc:
        sys.exit(f"\nSTOPPED: {exc}. Open the Ollama app and try again.")


if __name__ == "__main__":
    main()
