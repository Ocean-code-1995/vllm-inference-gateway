"""Gateway error responses and request correlation."""

import logging
import traceback
import uuid

import httpx
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from inference_gateway.observability.events import emit

from .request_diagnostics import RequestDiagnostics

STATUS_REASONS = {
    400: "invalid_request",
    401: "invalid_key",
    404: "not_found",
    405: "method_not_allowed",
    408: "body_timeout",
    413: "body_too_large",
    500: "internal_error",
    503: "model_unavailable",
}


def upstream_reason(exc: Exception) -> str:
    """Classify an upstream failure without including response content.

    Args:
        exc: Transport, response status or decoding failure.
    Returns:
        A stable diagnostic category.
    """
    if isinstance(exc, httpx.TimeoutException):
        return "upstream_timeout"
    if isinstance(exc, httpx.ConnectError):
        return "upstream_connect_error"
    if isinstance(exc, httpx.HTTPStatusError):
        return "upstream_http_error"
    if isinstance(exc, httpx.HTTPError):
        return "upstream_transport_error"
    return "invalid_upstream_response"


def failure(
    status: int,
    message: str,
    request_id: str,
    *,
    reason: str | None = None,
    retry_after: int | None = None,
) -> JSONResponse:
    """Create a safe client error envelope.

    Args:
        status: HTTP status.
        message: Public diagnostic.
        request_id: Correlation ID.
        reason: Public machine-readable category overriding the status default.
        retry_after: Known retry delay in whole seconds, when available.
    Returns:
        OpenAI-style JSON response.
    """
    headers = {"x-request-id": request_id}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return JSONResponse(
        {
            "error": {
                "message": message,
                "type": "gateway_error",
                "code": status,
                "reason": reason or STATUS_REASONS.get(status, "request_failed"),
            },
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
    message = "Check the chat request fields and types."
    for error in exc.errors():
        location = error.get("loc", ())
        if len(location) < 2 or location[0] != "body":
            continue
        field = location[1]
        if field in {
            "model",
            "messages",
            "stream",
            "stream_options",
            "max_tokens",
            "temperature",
            "top_p",
            "chat_template_kwargs",
        }:
            message = f"Check the '{field}' field in the chat request."
            break
    return failure(400, message, request.state.request_id)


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

    def __init__(self, app: ASGIApp, target: str, model: str) -> None:
        """Wrap the gateway.

        Args:
            app: Downstream application.
            target: Deployment runtime name.
            model: Configured model alias.
        Returns:
            None after initialization.
        """
        self.app = app
        self.target = target
        self.model = model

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

        path = scope["path"]
        chat = path == "/v1/chat/completions" and scope["method"] == "POST"
        diagnostics = RequestDiagnostics(rid, self.target, self.model)
        scope["state"]["diagnostics"] = diagnostics
        status: int | None = None

        async def respond(event: Message) -> None:
            """Attach correlation metadata to response headers.

            Args:
                event: Response event.
            Returns:
                None after forwarding the event.
            """
            nonlocal status
            if event["type"] == "http.response.start":
                status = event["status"]
                MutableHeaders(scope=event)["x-request-id"] = rid
            try:
                await send(event)
            except OSError:
                diagnostics.disconnected()
                raise
            if event["type"] == "http.response.body" and not event.get("more_body"):
                diagnostics.response_sent = True

        try:
            await self.app(scope, receive, respond)
        except Exception as exc:
            if diagnostics.outcome == "client_disconnected":
                return
            diagnostics.outcome = "internal_error"
            diagnostics.reason = type(exc).__name__
            diagnostics.stack = " > ".join(
                f"{frame.name}:{frame.lineno}"
                for frame in traceback.extract_tb(exc.__traceback__)[-12:]
            )
            if status is not None:
                # The HTTP status is committed. Let the server close the transport.
                raise RuntimeError(
                    f"Gateway response interrupted (request_id={rid})"
                ) from None
            await failure(500, "Internal gateway error.", rid)(scope, receive, respond)
        finally:
            code = status or 0
            route = getattr(scope.get("route"), "path", None)
            route = route or (
                path
                if path
                in {
                    "/v1/chat/completions",
                    "/gateway/v1/token-count",
                    "/v1/models",
                    "/readyz",
                    "/healthz",
                }
                else "unmatched"
            )
            default = "completed" if diagnostics.response_sent else "interrupted"
            if code >= 500:
                default = "failed"
            elif code >= 400:
                default = "rejected"
            outcome = diagnostics.outcome or default
            severity = logging.INFO if chat else logging.DEBUG
            if (
                outcome
                in {"internal_error", "upstream_interrupted", "incomplete_stream"}
                or code >= 500
            ):
                severity = logging.ERROR
            elif code >= 400:
                severity = logging.WARNING
            if path in {"/healthz", "/readyz"} and outcome != "internal_error":
                severity = logging.DEBUG
            if diagnostics.reason is None:
                diagnostics.reason = STATUS_REASONS.get(code)
            emit(
                "chat_finished" if chat else "request_finished",
                severity,
                request_id=rid,
                target=diagnostics.target,
                model=diagnostics.model,
                stream=diagnostics.stream,
                first_text_ms=diagnostics.first_text_ms,
                output_tokens=diagnostics.output_tokens,
                reason=diagnostics.reason,
                stack=diagnostics.stack,
                route=route,
                outcome=outcome,
                status=status,
                duration_ms=diagnostics.elapsed_ms(),
            )
