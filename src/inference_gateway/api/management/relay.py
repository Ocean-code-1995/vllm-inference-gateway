"""Allowlisted streaming relay from the HTTPS test client to local inference."""

import re
from pathlib import Path

import anyio
import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.types import Receive, Scope, Send

from inference_gateway.config.loader import load_connection


def chat_routes(root: Path, port: int) -> APIRouter:
    """Expose the same-origin playground without forwarding operator credentials.

    Args:
        root: Installation used to resolve the inference port.
        port: Local management listener, excluded to prevent relay loops.
    Returns:
        Router with only inference and model discovery endpoints.
    """
    app = APIRouter()

    @app.get("/v1/models")
    @app.get("/gateway/v1/models/{alias:path}/capabilities")
    @app.post("/gateway/v1/token-count")
    @app.post("/v1/chat/completions")
    async def relay(request: Request) -> Response:
        """Relay only Chat routes and inference credentials to the local gateway.

        Args:
            request: Chat request carrying its own inference key.
        Returns:
            Streaming or JSON response without operator session headers.
        """
        path = request.url.path
        if "alias" in request.path_params and not re.fullmatch(
            r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*(/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*)*",
            request.path_params["alias"],
        ):
            return Response(status_code=400)
        auth = request.headers.getlist("authorization")
        if len(auth) != 1:
            return Response(status_code=401)
        try:
            connection = load_connection(root)
        except (OSError, ValueError):
            return Response(status_code=503)
        if connection.gateway_port == port:
            return Response(status_code=503)
        client = httpx.AsyncClient(
            base_url=connection.base_url,
            trust_env=False,
            timeout=httpx.Timeout(120, connect=3),
        )
        outgoing = client.build_request(
            request.method,
            path,
            headers={
                "Authorization": auth[0],
                "Content-Type": "application/json",
                "Accept-Encoding": "identity",
            },
            content=request.stream() if request.method == "POST" else None,
        )
        try:
            upstream = await client.send(outgoing, stream=True)
        except httpx.HTTPError:
            await client.aclose()
            return JSONResponse(
                {"error": {"message": "Gateway unavailable."}}, status_code=503
            )
        except BaseException:
            with anyio.CancelScope(shield=True):
                await client.aclose()
            raise
        return Relay(client, upstream)

    return app


class Relay(StreamingResponse):
    """Close the upstream transport on downstream cancellation."""

    def __init__(self, client: httpx.AsyncClient, upstream: httpx.Response) -> None:
        """Transfer ownership of the response.

        Args:
            client: Per-request client.
            upstream: Open inference response.
        Returns:
            None after selecting public response headers.
        """
        self.client = client
        self.upstream = upstream
        headers = {
            k: v
            for k, v in upstream.headers.items()
            if k in {"content-type", "retry-after", "x-request-id", "www-authenticate"}
        }
        super().__init__(
            upstream.aiter_bytes(),
            status_code=upstream.status_code,
            headers={**headers, "cache-control": "no-store"},
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Close both transports on completion or cancellation.

        Args:
            scope: Browser request scope.
            receive: Incoming ASGI events.
            send: Downstream response channel.
        Returns:
            None after closing the gateway connection.
        """
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                await self.upstream.aclose()
                await self.client.aclose()
