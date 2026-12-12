"""Authenticate and bound requests before FastAPI reads or parses their bodies."""

import math
import time
from collections import deque
from pathlib import Path

import anyio
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .auth import authenticate
from .errors import failure
from .request_diagnostics import RequestDiagnostics
from ..config.gateway import AdmissionLimits, GatewayTimeouts


class Admission:
    """Single-worker admission limits shared by requests in one process."""

    def __init__(
        self,
        app: ASGIApp,
        keys: Path,
        limits: AdmissionLimits,
        timeouts: GatewayTimeouts,
    ) -> None:
        """Configure the request guard.

        Args:
            app: Protected service.
            keys: Verifier directory.
            limits: Per-client quotas and maximum body size.
            timeouts: Request timing policy.
        Returns:
            None after initialization.
        """
        self.app = app
        self.keys = keys
        self.limits = limits
        self.timeouts = timeouts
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
        diagnostics: RequestDiagnostics = scope["state"]["diagnostics"]
        rid = diagnostics.request_id
        if scope["path"] in {"/healthz", "/readyz"} or (
            scope["method"] in {"GET", "HEAD"}
            and (scope["path"] == "/console" or scope["path"].startswith("/console/"))
        ):
            await self.app(scope, receive, send)
            return
        credentials = Headers(scope=scope).getlist("authorization")
        key = authenticate(self.keys, credentials[0]) if len(credentials) == 1 else None
        if key is None:
            await failure(
                401,
                "Supply a valid gateway bearer key in the Authorization header.",
                rid,
            )(scope, receive, send)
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
        chat = (
            scope["path"] in {"/v1/chat/completions", "/gateway/v1/token-count"}
            and scope["method"] == "POST"
        )
        if len(starts) >= self.limits.requests_per_minute:
            diagnostics.reason = "rate_limit"
            delay = max(1, math.ceil(60 - (now - starts[0])))
            await failure(
                429,
                f"Request limit reached for this key. Retry in {delay} seconds.",
                rid,
                reason=diagnostics.reason,
                retry_after=delay,
            )(scope, receive, send)
            return
        if chat and self.active.get(key, 0) >= self.limits.concurrent_chats:
            diagnostics.reason = "concurrency_limit"
            await failure(
                429,
                "Too many active requests for this key. Wait for one to finish or cancel it.",
                rid,
                reason=diagnostics.reason,
            )(scope, receive, send)
            return
        starts.append(now)
        if not chat:
            await self.app(scope, receive, send)
            return
        self.active[key] = self.active.get(key, 0) + 1
        try:
            await self.chat(scope, receive, send, rid)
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
        diagnostics: RequestDiagnostics = scope["state"]["diagnostics"]
        body = bytearray()
        try:
            with anyio.fail_after(self.timeouts.receive_body):
                while True:
                    event = await receive()
                    if event["type"] == "http.disconnect":
                        diagnostics.disconnected()
                        return
                    chunk = event.get("body", b"")
                    if len(body) + len(chunk) > self.limits.body_bytes:
                        await failure(
                            413,
                            f"Request exceeds {self.limits.body_bytes / 1024**2:g} MiB.",
                            rid,
                        )(scope, receive, send)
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
                diagnostics.disconnected()
                group.cancel_scope.cancel()

            group.start_soon(monitor)
            try:
                await self.app(scope, replay, send)
            finally:
                group.cancel_scope.cancel()
