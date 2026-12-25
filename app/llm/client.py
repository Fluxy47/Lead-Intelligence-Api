"""Transport client for an OpenAI-style chat completions endpoint.

This module sends a request and classifies what comes back. It knows nothing
about leads, prompts, or schemas. Failure types live in app.llm.exceptions.
"""

import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.llm.exceptions import (
    LLMAuthError,
    LLMConnectionError,
    LLMEmptyResponseError,
    LLMGenerationError,
    LLMIncompleteResponseError,
    LLMMalformedResponseError,
    LLMRateLimitError,
    LLMRequestError,
    LLMServerError,
    LLMTimeoutError,
)


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class LLMResponse:
    content: str
    model: str
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_seconds: float
    provider_request_id: str | None
    tool_calls: tuple[ToolCall, ...] = ()


def _parse_retry_after(value: str | None) -> float | None:
    """Parse a Retry-After header given in seconds. The HTTP-date form is not supported."""
    if value is None:
        return None
    try:
        seconds = float(value)
    except ValueError:
        return None
    return seconds if seconds >= 0 else None


def _raise_for_status(response: httpx.Response) -> None:
    """Turn an HTTP error from the provider into the matching error class."""
    status = response.status_code
    detail = f"Provider returned HTTP {status}: {response.text[:200]}"

    if status in (401, 403):
        raise LLMAuthError(detail)
    if status == 429:
        retry_after = _parse_retry_after(response.headers.get("Retry-After"))
        raise LLMRateLimitError(detail, retry_after=retry_after)
    if status >= 500:
        raise LLMServerError(detail)
    if status == 400 and (
        "json_validate_failed" in response.text or "tool_use_failed" in response.text
    ):
        raise LLMGenerationError(detail)
    raise LLMRequestError(detail)


class LLMClient:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        api_url: str,
        timeout_seconds: float,
        max_completion_tokens: int,
        http: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._api_url = api_url
        self._timeout_seconds = timeout_seconds
        self._max_completion_tokens = max_completion_tokens
        self._http = http if http is not None else httpx.Client()
        self._owns_http = http is None

    def close(self) -> None:
        """Close the connection pool, if this client created it."""
        if self._owns_http:
            self._http.close()

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        response_format: dict[str, Any] | None = None,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        """Send one request and return the text or tool calls. Raises an LLMError on any failure."""
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": temperature,
            "max_completion_tokens": self._max_completion_tokens,
        }
        if response_format is not None:
            payload["response_format"] = response_format
        if tools is not None:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        headers = {"Authorization": f"Bearer {self._api_key}"}

        start = time.perf_counter()
        try:
            response = self._http.post(
                self._api_url,
                json=payload,
                headers=headers,
                timeout=self._timeout_seconds,
            )
        except httpx.TimeoutException as exc:  # must come before TransportError
            raise LLMTimeoutError(f"LLM request timed out: {exc!r}") from exc
        except httpx.TransportError as exc:
            raise LLMConnectionError(f"LLM connection failed: {exc!r}") from exc
        latency = time.perf_counter() - start

        if not response.is_success:
            _raise_for_status(response)

        try:
            body = response.json()
            choice = body["choices"][0]
            content = choice["message"].get("content")
            finish_reason = choice["finish_reason"]
            tool_calls = tuple(
                ToolCall(call["id"], call["function"]["name"], call["function"]["arguments"])
                for call in choice["message"].get("tool_calls") or []
            )
            usage = body.get("usage") or {}
            model = body.get("model", self._model)
            request_id = body.get("id")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise LLMMalformedResponseError(
                f"Unexpected response body: {response.text[:200]}"
            ) from exc

        if finish_reason not in ("stop", "tool_calls"):
            raise LLMIncompleteResponseError(f"Generation stopped early: finish_reason={finish_reason!r}")
        if not content and not tool_calls:
            raise LLMEmptyResponseError("Model returned empty content")

        return LLMResponse(
            content=content or "",
            model=model,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            latency_seconds=latency,
            provider_request_id=request_id,
            tool_calls=tool_calls,
        )