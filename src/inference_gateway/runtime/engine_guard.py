"""Restrict each private vLLM listener to the gateway's upstream contract."""

import os
import secrets

from starlette.datastructures import Headers
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send


class EngineGuard:
    """Limit the engine's full routing table to health, discovery and chat."""

    def __init__(self, app: ASGIApp) -> None:
        """Load the independent upstream credential.

        Args:
            app: Native vLLM ASGI application.
        Returns:
            None once the private credential is configured.
        """
        token = os.environ.get("VLLM_API_KEY")
        if not token:
            raise ValueError("Missing private engine credential.")
        self.app = app
        self.authorization = ("Bearer " + token).encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass only the supported internal requests to vLLM.

        Args:
            scope: Connection metadata.
            receive: Incoming ASGI events.
            send: Response event sink.
        Returns:
            None after rejection or completion.
        """
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] == "http":
            route = (scope["method"], scope["path"])
            if route != ("GET", "/health"):
                credentials = Headers(scope=scope).getlist("authorization")
                if len(credentials) != 1 or not secrets.compare_digest(
                    credentials[0].encode(), self.authorization
                ):
                    await Response(status_code=401)(scope, receive, send)
                    return
                if route not in {
                    ("GET", "/v1/models"),
                    ("POST", "/v1/chat/completions"),
                    ("POST", "/tokenize"),
                }:
                    await Response(status_code=404)(scope, receive, send)
                    return
        await self.app(scope, receive, send)
