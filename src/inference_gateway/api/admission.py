"""Authenticate and bound requests before FastAPI reads or parses their bodies."""

import logging
import time
import uuid
from collections import deque
from pathlib import Path

import anyio
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .auth import authenticate

BODY_LIMIT = 8 * 1024**2
logger = logging.getLogger("uvicorn.error")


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


class Admission:
    """Single-worker admission limits shared by requests in one process."""

    def __init__(
        self, app: ASGIApp, keys: Path, per_minute: int = 60, concurrent: int = 2
    ) -> None:
        """Configure the request guard.

        Args:
            app: Protected service.
            keys: Verifier directory.
            per_minute: Starts per key per rolling minute.
            concurrent: Simultaneous chat requests per key.
        Returns:
            None after initialization.
        """
        self.app = app
        self.keys = keys
        self.per_minute = per_minute
        self.concurrent = concurrent
        self.starts: dict[str, deque[float]] = {}
        self.active: dict[str, int] = {}
        self.sweep = 0.0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Authenticate, reserve admission and release it on every exit path.

        Args:
            scope: ASGI connection metadata.
            receive: Incoming events.
            send: Response event sink.
        Returns:
            None after request completion or disconnect.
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

        if scope["path"] in {"/healthz", "/readyz"}:
            await self.app(scope, receive, respond)
            return
        credentials = Headers(scope=scope).getlist("authorization")
        key = authenticate(self.keys, credentials[0]) if len(credentials) == 1 else None
        if key is None:
            await failure(401, "Invalid bearer key.", rid)(scope, receive, respond)
            return
        now = time.monotonic()
        if now >= self.sweep:
            self.starts = {
                k: v for k, v in self.starts.items() if v and v[-1] > now - 60
            }
            self.sweep = now + 60
        starts = self.starts.setdefault(key, deque())
        while starts and starts[0] <= now - 60:
            starts.popleft()
        chat = scope["path"] == "/v1/chat/completions" and scope["method"] == "POST"
        if len(starts) >= self.per_minute or (
            chat and self.active.get(key, 0) >= self.concurrent
        ):
            await failure(429, "Client admission limit reached.", rid)(
                scope, receive, respond
            )
            return
        starts.append(now)
        logger.info("gateway request_id=%s key_id=%s", rid, key)
        if not chat:
            await self.app(scope, receive, respond)
            return
        self.active[key] = self.active.get(key, 0) + 1
        try:
            await self.chat(scope, receive, respond, rid)
        finally:
            self.active[key] -= 1
            if not self.active[key]:
                del self.active[key]

    async def chat(self, scope: Scope, receive: Receive, send: Send, rid: str) -> None:
        """Cap the raw body and cancel upstream work on transport disconnect.

        Args:
            scope: Chat request scope.
            receive: Original client events.
            send: Response sink.
            rid: Correlation ID.
        Returns:
            None after dispatch or rejection.
        """
        body = bytearray()
        try:
            with anyio.fail_after(30):
                while True:
                    event = await receive()
                    if event["type"] == "http.disconnect":
                        return
                    chunk = event.get("body", b"")
                    if len(body) + len(chunk) > BODY_LIMIT:
                        await failure(413, "Request exceeds 8 MiB.", rid)(
                            scope, receive, send
                        )
                        return
                    body.extend(chunk)
                    if not event.get("more_body"):
                        break
        except TimeoutError:
            await failure(408, "Request body timed out.", rid)(scope, receive, send)
            return
        consumed = False

        async def replay() -> Message:
            """Provide the bounded body to the schema parser.

            Returns:
                A complete request body event.
            """
            nonlocal consumed
            if consumed:
                await anyio.sleep_forever()
            consumed = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        async with anyio.create_task_group() as group:

            async def monitor() -> None:
                """Stop pending HTTP work when the client closes its connection.

                Returns:
                    None after disconnect.
                """
                while (await receive())["type"] != "http.disconnect":
                    pass
                group.cancel_scope.cancel()

            group.start_soon(monitor)
            try:
                await self.app(scope, replay, send)
            finally:
                group.cancel_scope.cancel()
