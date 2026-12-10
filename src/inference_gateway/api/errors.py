"""Gateway error responses and request correlation."""

import uuid

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send


def failure(status: int, message: str, request_id: str) -> JSONResponse:
    """Create a safe client error envelope.

    Args:
        status: HTTP status.
        message: Public diagnostic.
        request_id: Correlation ID.
    Returns:
        OpenAI-style JSON response.
    """
    headers = {"x-request-id": request_id}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if status == 429:
        headers["Retry-After"] = "60"
    return JSONResponse(
        {
            "error": {"message": message, "type": "gateway_error", "code": status},
            "request_id": request_id,
        },
        status_code=status,
        headers=headers,
    )


async def invalid(request: Request, exc: RequestValidationError) -> Response:
    """Report invalid fields without reflecting user data.

    Args:
        request: Current request.
        exc: Schema validation failure.
    Returns:
        Safe validation response.
    """
    return failure(400, "Invalid chat request.", request.state.request_id)


async def routing_error(request: Request, exc: HTTPException) -> Response:
    """Format routing errors consistently.

    Args:
        request: Current request.
        exc: HTTP routing error.
    Returns:
        Gateway error response.
    """
    return failure(exc.status_code, "Request unavailable.", request.state.request_id)


class RequestIdMiddleware:
    """Assign one correlation ID to each HTTP request and its response."""

    def __init__(self, app: ASGIApp) -> None:
        """Wrap the gateway.

        Args:
            app: Downstream application.
        Returns:
            None after initialization.
        """
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Attach correlation metadata before authentication and routing.

        Args:
            scope: Connection metadata.
            receive: Incoming ASGI events.
            send: Response event sink.
        Returns:
            None after forwarding the response.
        """
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        rid = uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = rid

        async def respond(event: Message) -> None:
            """Attach correlation metadata to response headers.

            Args:
                event: Response event.
            Returns:
                None after forwarding the event.
            """
            if event["type"] == "http.response.start":
                MutableHeaders(scope=event)["x-request-id"] = rid
            await send(event)

        await self.app(scope, receive, respond)
