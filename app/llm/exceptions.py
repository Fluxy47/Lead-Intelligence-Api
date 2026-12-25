"""Failure types raised by the LLM transport layer.

Each class carries a `retryable` flag so callers can decide what to do next
without inspecting messages or status codes.
"""


class LLMError(Exception):
    """Base class for every failure raised by app.llm."""

    retryable: bool = False


class LLMTimeoutError(LLMError):
    retryable = True


class LLMConnectionError(LLMError):
    retryable = True


class LLMRateLimitError(LLMError):
    retryable = True

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class LLMServerError(LLMError):
    retryable = True


class LLMAuthError(LLMError):
    """401/403: bad or unauthorized key. Retrying cannot fix this."""


class LLMGenerationError(LLMError):
    """400 json_validate_failed: the model broke the schema on this run. A new run can succeed."""

    retryable = True


class LLMRequestError(LLMError):
    """Other 4xx: our request is wrong. Retrying the same request cannot fix this."""


class LLMIncompleteResponseError(LLMError):
    """finish_reason was not 'stop', so the content may be cut off."""


class LLMEmptyResponseError(LLMError):
    """The model finished but returned no content."""


class LLMMalformedResponseError(LLMError):
    """HTTP 200, but the body is not the shape we expect."""

class LLMInvalidOutputError(LLMError):
    """The model answered, but the content failed validation against our schema.

    `retryable` stays False because it means "send the same request again".
    This failure is fixed by re-asking with the error attached, not by repeating
    the request. The re-ask loop lives in the analyzer.
    """

    def __init__(self, message: str, *, raw_content: str, error_summary: str) -> None:
        super().__init__(message)
        self.raw_content = raw_content
        self.error_summary = error_summary


class LLMAnalysisFailedError(LLMError):
    """Every attempt to analyze a lead failed, or a non-retryable failure stopped the loop.

    `last_error` is the underlying failure; inspect its type to see why.
    """

    def __init__(self, message: str, *, attempts: int, last_error: LLMError) -> None:
        super().__init__(message)
        self.attempts = attempts
        self.last_error = last_error