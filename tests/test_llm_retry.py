import json

import pytest

from app.llm.client import LLMResponse
from app.llm.exceptions import (
    LLMAnalysisFailedError,
    LLMAuthError,
    LLMIncompleteResponseError,
    LLMInvalidOutputError,
    LLMRateLimitError,
    LLMServerError,
    LLMTimeoutError,
)
from app.llm.retry import RetryPolicy, analyze_lead_with_retry


@pytest.fixture(autouse=True)
def clean_tables() -> None:
    """Override conftest's DB-truncating fixture: these tests never touch the database."""


def payload(**overrides) -> str:
    data = {
        "lead_score": 85,
        "intent": "purchase_inquiry",
        "reason": "Clear scope and budget.",
        "recommended_action": "contact_immediately",
    }
    data.update(overrides)
    return json.dumps(data)


VALID = payload()
INVALID = payload(lead_score=101)


class ScriptedClient:
    """Returns or raises the scripted outcomes in order; records every request."""

    def __init__(self, *outcomes) -> None:
        self._outcomes = list(outcomes)
        self.calls: list[list[dict[str, str]]] = []

    def complete(self, messages, *, response_format=None, temperature=0.0) -> LLMResponse:
        self.calls.append(messages)
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return LLMResponse(
            content=outcome,
            model="test-model",
            prompt_tokens=10,
            completion_tokens=5,
            latency_seconds=0.1,
            provider_request_id="req-1",
        )


def run(client, sleeps, *, policy=RetryPolicy()):
    return analyze_lead_with_retry(
        client,
        message="We need a CRM.",
        company="Acme",
        policy=policy,
        sleep=sleeps.append,
        clock=lambda: 0.0,
        rng=lambda low, high: high,  # deterministic: always the jitter ceiling
    )


def test_success_on_first_attempt():
    sleeps = []
    client = ScriptedClient(VALID)

    result = run(client, sleeps)

    assert result.attempts == 1
    assert result.analysis.lead_score == 85
    assert len(client.calls) == 1
    assert sleeps == []


def test_invalid_output_is_reasked_with_the_validation_error():
    sleeps = []
    client = ScriptedClient(INVALID, VALID)

    result = run(client, sleeps)

    assert result.attempts == 2
    assert sleeps == []  # content failures are re-asked immediately
    second_call = client.calls[1]
    assert [m["role"] for m in second_call] == ["system", "user", "assistant", "user"]
    assert second_call[2]["content"] == INVALID
    assert "lead_score" in second_call[3]["content"]


def test_retryable_transport_errors_back_off_then_succeed():
    sleeps = []
    client = ScriptedClient(LLMServerError("a"), LLMTimeoutError("b"), VALID)

    result = run(client, sleeps)

    assert result.attempts == 3
    assert sleeps == [0.5, 1.0]  # ceiling doubles: 0.5 * 2**0, 0.5 * 2**1


def test_retry_after_header_overrides_backoff():
    sleeps = []
    client = ScriptedClient(LLMRateLimitError("rate limited", retry_after=2.0), VALID)

    result = run(client, sleeps)

    assert result.attempts == 2
    assert sleeps == [2.0]


def test_retry_after_beyond_deadline_gives_up_without_sleeping():
    sleeps = []
    client = ScriptedClient(LLMRateLimitError("rate limited", retry_after=5.0), VALID)

    with pytest.raises(LLMAnalysisFailedError) as exc_info:
        run(client, sleeps, policy=RetryPolicy(deadline_seconds=1.0))

    assert exc_info.value.attempts == 1
    assert len(client.calls) == 1
    assert sleeps == []


def test_invalid_output_exhausts_the_budget():
    sleeps = []
    client = ScriptedClient(INVALID, INVALID, INVALID)

    with pytest.raises(LLMAnalysisFailedError) as exc_info:
        run(client, sleeps)

    error = exc_info.value
    assert error.attempts == 3
    assert isinstance(error.last_error, LLMInvalidOutputError)
    assert error.__cause__ is error.last_error
    assert len(client.calls) == 3


def test_transport_errors_exhaust_the_budget_without_a_final_sleep():
    sleeps = []
    client = ScriptedClient(LLMTimeoutError("1"), LLMTimeoutError("2"), LLMTimeoutError("3"))

    with pytest.raises(LLMAnalysisFailedError) as exc_info:
        run(client, sleeps)

    assert exc_info.value.attempts == 3
    assert isinstance(exc_info.value.last_error, LLMTimeoutError)
    assert sleeps == [0.5, 1.0]


@pytest.mark.parametrize(
    "error", [LLMAuthError("bad key"), LLMIncompleteResponseError("truncated")]
)
def test_non_retryable_errors_stop_immediately(error):
    sleeps = []
    client = ScriptedClient(error, VALID)

    with pytest.raises(LLMAnalysisFailedError) as exc_info:
        run(client, sleeps)

    assert exc_info.value.attempts == 1
    assert exc_info.value.last_error is error
    assert len(client.calls) == 1
    assert sleeps == []


def test_feedback_survives_a_later_transport_error():
    sleeps = []
    client = ScriptedClient(INVALID, LLMTimeoutError("slow"), VALID)

    result = run(client, sleeps)

    assert result.attempts == 3
    assert [m["role"] for m in client.calls[2]] == ["system", "user", "assistant", "user"]
    assert sleeps == [1.0]  # no sleep after the invalid reply; backoff after the timeout


def test_single_attempt_policy_never_retries():
    sleeps = []
    client = ScriptedClient(INVALID, VALID)

    with pytest.raises(LLMAnalysisFailedError) as exc_info:
        run(client, sleeps, policy=RetryPolicy(max_attempts=1))

    assert exc_info.value.attempts == 1
    assert len(client.calls) == 1


def test_unclassified_exceptions_are_not_swallowed():
    with pytest.raises(ValueError):
        run(ScriptedClient(ValueError("bug")), [])


def test_policy_rejects_zero_attempts():
    with pytest.raises(ValueError):
        RetryPolicy(max_attempts=0)