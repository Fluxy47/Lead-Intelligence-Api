"""Retry policy around lead analysis.

One attempts budget covers both failure families:
- retryable transport failures (timeout, connection, 429, 5xx): retried after a backoff delay
- invalid output: re-asked immediately, with the validation error appended to the conversation
Any other classified failure stops the loop at once. Unclassified exceptions (bugs) propagate.
"""

import random
import time
from collections.abc import Callable
from dataclasses import dataclass, replace

from app.llm.analyzer import AnalysisResult, CompletionClient, analyze_lead
from app.llm.exceptions import (
    LLMAnalysisFailedError,
    LLMError,
    LLMInvalidOutputError,
    LLMRateLimitError,
)


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_seconds: float = 0.5
    max_delay_seconds: float = 4.0
    deadline_seconds: float = 20.0

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if self.base_delay_seconds < 0 or self.max_delay_seconds < 0 or self.deadline_seconds <= 0:
            raise ValueError("delays must be non-negative and deadline_seconds must be positive")


def _feedback_messages(error: LLMInvalidOutputError) -> list[dict[str, str]]:
    return [
        {"role": "assistant", "content": error.raw_content},
        {
            "role": "user",
            "content": (
                f"Your previous reply was invalid: {error.error_summary}. "
                "Reply again with a corrected JSON object only."
            ),
        },
    ]


def _backoff_delay(
    policy: RetryPolicy,
    failed_attempt: int,
    error: LLMError,
    rng: Callable[[float, float], float],
) -> float:
    if isinstance(error, LLMRateLimitError) and error.retry_after is not None:
        return error.retry_after
    ceiling = min(policy.max_delay_seconds, policy.base_delay_seconds * 2 ** (failed_attempt - 1))
    return rng(0.0, ceiling)  # full jitter


def analyze_lead_with_retry(
    client: CompletionClient,
    *,
    message: str,
    company: str | None,
    policy: RetryPolicy = RetryPolicy(),
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    rng: Callable[[float, float], float] = random.uniform,
) -> AnalysisResult:
    """Analyze a lead, retrying within the policy's budget.

    Returns the result with `attempts` set. Every failure of the LLM layer surfaces
    as LLMAnalysisFailedError; exceptions that are not LLMError are not caught.
    """
    started = clock()
    feedback: list[dict[str, str]] = []
    last_error: LLMError | None = None

    for attempt in range(1, policy.max_attempts + 1):
        try:
            result = analyze_lead(client, message=message, company=company, extra_messages=feedback)
            return replace(result, attempts=attempt)
        except LLMInvalidOutputError as exc:  # must come before LLMError: it is a subclass
            last_error = exc
            feedback = _feedback_messages(exc)
            delay = 0.0
        except LLMError as exc:
            if not exc.retryable:
                raise LLMAnalysisFailedError(
                    f"Non-retryable failure on attempt {attempt}: {exc}",
                    attempts=attempt,
                    last_error=exc,
                ) from exc
            last_error = exc
            delay = _backoff_delay(policy, attempt, exc, rng)

        if attempt == policy.max_attempts:
            break
        if clock() - started + delay > policy.deadline_seconds:
            break
        if delay > 0:
            sleep(delay)

    assert last_error is not None  # the loop body ran at least once and always sets it
    raise LLMAnalysisFailedError(
        f"Analysis failed after {attempt} attempt(s): {last_error}",
        attempts=attempt,
        last_error=last_error,
    ) from last_error