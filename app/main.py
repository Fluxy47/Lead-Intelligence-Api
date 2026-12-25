"""Creates the app, connects the endpoints, and gives every error the same JSON shape."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import LOG_LEVEL
from app.exceptions import AppError
from app.schemas import ErrorResponse, FieldError
from app.request_id import RequestIDMiddleware, setup_logging
from app.outreach_routes import router as outreach_router
from app.routes import router

setup_logging(LOG_LEVEL)

logger = logging.getLogger("lead_api")

app = FastAPI(title="Lead Intelligence API", version="0.2.0")
app.add_middleware(RequestIDMiddleware)
app.include_router(router)
app.include_router(outreach_router)



@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    """Answer an expected error with its own status code."""
    body = ErrorResponse(error_code=exc.error_code, message=exc.message)
    return JSONResponse(status_code=exc.status_code, content=body.model_dump())


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    """Answer a malformed request with 422 and the list of wrong fields."""
    details = [
        FieldError(
            field=".".join(str(part) for part in err["loc"] if part != "body"),
            message=err["msg"],
        )
        for err in exc.errors()
    ]
    body = ErrorResponse(
        error_code="VALIDATION_ERROR",
        message="Request validation failed.",
        details=details,
    )
    return JSONResponse(status_code=422, content=body.model_dump())


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    """Log a crash in full, and answer with a generic 500."""
    request_id = getattr(request.state, "request_id", "-")
    logger.exception(
        "Unhandled error on %s %s",
        request.method,
        request.url.path,
        extra={"request_id": request_id},
    )
    body = ErrorResponse(
        error_code="INTERNAL_ERROR",
        message="Something went wrong on our side.",
    )
    return JSONResponse(
        status_code=500,
        content=body.model_dump(),
        headers={"X-Request-ID": request_id},
    )