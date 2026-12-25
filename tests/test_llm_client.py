import json

import httpx
import pytest

from app.llm.client import LLMClient
from app.llm.exceptions import (
    LLMAuthError,
    LLMConnectionError,
    LLMEmptyResponseError,
    LLMError,
    LLMGenerationError,
    LLMIncompleteResponseError,
    LLMMalformedResponseError,
    LLMRateLimitError,
    LLMRequestError,
    LLMServerError,
    LLMTimeoutError,
)

MESSAGES = [{"role": "user", "content": "hi"}]

@pytest.fixture(autouse=True)
def clean_tables() -> None:
    """Override conftest's DB-truncating fixture: these tests never touch the database."""


def make_client(handler) -> LLMClient:
    return LLMClient(
        api_key="test-key",
        model="test-model",
        api_url="https://llm.test/v1/chat/completions",
        timeout_seconds=5.0,
        max_completion_tokens=256,
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def ok_body(content="hello", finish_reason="stop") -> dict:
    return {
        "id": "chatcmpl-1",
        "model": "test-model",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": finish_reason,
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }


def test_success_returns_parsed_response():
    client = make_client(lambda request: httpx.Response(200, json=ok_body("hello")))

    result = client.complete(MESSAGES)

    assert result.content == "hello"
    assert result.model == "test-model"
    assert result.prompt_tokens == 10
    assert result.completion_tokens == 5
    assert result.provider_request_id == "chatcmpl-1"
    assert result.latency_seconds >= 0


def test_request_shape_without_response_format():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = request.headers
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json=ok_body())

    make_client(handler).complete(MESSAGES, temperature=0.0)

    assert captured["headers"]["authorization"] == "Bearer test-key"
    assert captured["body"]["model"] == "test-model"
    assert captured["body"]["messages"] == MESSAGES
    assert captured["body"]["temperature"] == 0.0
    assert captured["body"]["max_completion_tokens"] == 256
    assert "response_format" not in captured["body"]


def test_request_includes_response_format_when_given():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json=ok_body())

    response_format = {"type": "json_object"}
    make_client(handler).complete(MESSAGES, response_format=response_format)

    assert captured["body"]["response_format"] == response_format


@pytest.mark.parametrize(
    "status, error_type",
    [
        (401, LLMAuthError),
        (403, LLMAuthError),
        (429, LLMRateLimitError),
        (500, LLMServerError),
        (503, LLMServerError),
        (400, LLMRequestError),
        (404, LLMRequestError),
    ],
)
def test_http_errors_are_classified(status, error_type):
    client = make_client(lambda request: httpx.Response(status, json={"error": {"message": "x"}}))

    with pytest.raises(error_type):
        client.complete(MESSAGES)


def test_schema_generation_failure_is_retryable():
    body = {"error": {"code": "json_validate_failed", "message": "Failed to generate JSON"}}
    client = make_client(lambda request: httpx.Response(400, json=body))

    with pytest.raises(LLMGenerationError) as exc_info:
        client.complete(MESSAGES)

    assert exc_info.value.retryable is True


def test_rate_limit_exposes_retry_after_seconds():
    client = make_client(lambda request: httpx.Response(429, headers={"Retry-After": "2"}, json={}))

    with pytest.raises(LLMRateLimitError) as exc_info:
        client.complete(MESSAGES)

    assert exc_info.value.retry_after == 2.0


def test_rate_limit_without_header_has_no_retry_after():
    client = make_client(lambda request: httpx.Response(429, json={}))

    with pytest.raises(LLMRateLimitError) as exc_info:
        client.complete(MESSAGES)

    assert exc_info.value.retry_after is None


def test_tool_calls_are_parsed_and_tools_are_sent():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        body = ok_body(content=None, finish_reason="tool_calls")
        body["choices"][0]["message"]["tool_calls"] = [
            {"id": "c1", "type": "function", "function": {"name": "find", "arguments": "{}"}}
        ]
        return httpx.Response(200, json=body)

    result = make_client(handler).complete(MESSAGES, tools=[{"type": "function"}])

    assert [(call.id, call.name, call.arguments) for call in result.tool_calls] == [("c1", "find", "{}")]
    assert result.content == ""
    assert captured["tool_choice"] == "auto"


def test_timeout_is_classified():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(LLMTimeoutError):
        make_client(handler).complete(MESSAGES)


def test_connection_failure_is_classified():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(LLMConnectionError):
        make_client(handler).complete(MESSAGES)


def test_truncated_output_raises_incomplete():
    client = make_client(lambda request: httpx.Response(200, json=ok_body(content="", finish_reason="length")))

    with pytest.raises(LLMIncompleteResponseError):
        client.complete(MESSAGES)


@pytest.mark.parametrize("content", ["", None])
def test_empty_content_raises_empty(content):
    client = make_client(lambda request: httpx.Response(200, json=ok_body(content=content)))

    with pytest.raises(LLMEmptyResponseError):
        client.complete(MESSAGES)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json={"unexpected": 1}),
        httpx.Response(200, json=["a", "list"]),
    ],
)
def test_malformed_body_raises_malformed(response):
    client = make_client(lambda request: response)

    with pytest.raises(LLMMalformedResponseError):
        client.complete(MESSAGES)


@pytest.mark.parametrize(
    "error_type, expected",
    [
        (LLMTimeoutError, True),
        (LLMConnectionError, True),
        (LLMRateLimitError, True),
        (LLMServerError, True),
        (LLMAuthError, False),
        (LLMRequestError, False),
        (LLMIncompleteResponseError, False),
        (LLMEmptyResponseError, False),
        (LLMMalformedResponseError, False),
    ],
)
def test_retryable_flags(error_type, expected):
    assert issubclass(error_type, LLMError)
    assert error_type.retryable is expected