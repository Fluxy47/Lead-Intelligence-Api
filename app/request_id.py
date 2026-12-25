"""Gives every request an ID and writes it on each log line."""

import logging
import re
import time
import uuid
from contextvars import ContextVar

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger("lead_api.request")

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")

# Accept only short, boring IDs. A raw header value could contain
# newlines and forge log lines (log injection).
_VALID_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class RequestIDMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = dict(scope["headers"]).get(b"x-request-id", b"").decode("latin-1")
        request_id = incoming if _VALID_ID.match(incoming) else uuid.uuid4().hex

        # Readable as request.state.request_id by code running outside
        # this middleware (e.g. the catch-all 500 handler).
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_ctx.set(request_id)

        status_code = 500
        start = time.perf_counter()

        async def send_with_id(message: Message) -> None:
            """Add the request ID header to the answer, and remember its status."""
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            logger.info(
                "request completed method=%s path=%s status=%s duration_ms=%.1f",
                scope["method"],
                scope["path"],
                status_code,
                (time.perf_counter() - start) * 1000,
            )
            request_id_ctx.reset(token)


class RequestIDFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        """Add the current request ID to a log record."""
        # An explicit extra={"request_id": ...} wins over the context value.
        if not hasattr(record, "request_id"):
            record.request_id = request_id_ctx.get()
        return True


def setup_logging(level: int | str = logging.INFO) -> None:
    """Set the log format and level for the whole app."""
    handler = logging.StreamHandler()
    handler.addFilter(RequestIDFilter())
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s")
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)