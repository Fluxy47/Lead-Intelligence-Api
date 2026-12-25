"""Expected errors. app/main.py turns each one into a JSON answer with its status code."""

class AppError(Exception):
    """Base class for expected, business-level errors."""

    def __init__(self, status_code: int, error_code: str, message: str):
        self.status_code = status_code
        self.error_code = error_code
        self.message = message
        super().__init__(message)


class DisposableEmailError(AppError):
    def __init__(self):
        super().__init__(
            status_code=400,
            error_code="DISPOSABLE_EMAIL",
            message="Disposable/throwaway email addresses are not accepted.",
        )

class LowEffortMessageError(AppError):
    def __init__(self):
        super().__init__(
            status_code=400,
            error_code="LOW_EFFORT_MESSAGE",
            message="Message must contain meaningful content, not repeated characters.",
        )


class AssistantUnavailableError(AppError):
    def __init__(self):
        super().__init__(
            status_code=503,
            error_code="ASSISTANT_UNAVAILABLE",
            message="The assistant can't answer right now. Please try again later.",
        )


class KnowledgeBaseEmptyError(AppError):
    def __init__(self):
        super().__init__(
            status_code=503,
            error_code="KNOWLEDGE_BASE_EMPTY",
            message="No documents have been loaded yet.",
        )


class NotFoundError(AppError):
    def __init__(self, what: str):
        super().__init__(
            status_code=404, error_code="NOT_FOUND", message=f"There is no {what} with this ID."
        )


class LeadNotReadyError(AppError):
    def __init__(self, reason: str):
        super().__init__(status_code=409, error_code="LEAD_NOT_READY", message=reason)


class DraftExistsError(AppError):
    def __init__(self):
        super().__init__(
            status_code=409,
            error_code="DRAFT_EXISTS",
            message="This lead already has a pending or approved draft.",
        )


class DraftAlreadyReviewedError(AppError):
    def __init__(self):
        super().__init__(
            status_code=409,
            error_code="DRAFT_ALREADY_REVIEWED",
            message="This draft was already reviewed.",
        )


class ReviewAccessError(AppError):
    def __init__(self):
        super().__init__(
            status_code=401, error_code="REVIEW_ACCESS_DENIED", message="The review token is wrong."
        )
