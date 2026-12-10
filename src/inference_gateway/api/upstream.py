"""Probe the pinned upstream and relay its responses with bounded I/O."""

import base64
from collections.abc import AsyncIterator
from io import BytesIO

import anyio
import httpx
from PIL import Image
from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

from ..profiles.models import ModelServingProfile
from .settings import GatewayTimeouts


class UpstreamStream(StreamingResponse):
    """Own the upstream response until the downstream finishes or disconnects."""

    def __init__(self, response: httpx.Response) -> None:
        """Forward SSE bytes as they arrive.

        Args:
            response: An open upstream response.
        Returns:
            None after binding the source stream.
        """
        self.upstream = response
        super().__init__(
            self.events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    async def events(self) -> AsyncIterator[bytes]:
        """Relay partial output and leave an interrupted stream incomplete.

        Yields:
            Upstream bytes without generating any terminal event.
        """
        try:
            async for chunk in self.upstream.aiter_bytes():
                yield chunk
        except httpx.HTTPError:
            return

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Close the upstream stream even on cancellation.

        Args:
            scope: HTTP request metadata.
            receive: Incoming ASGI events.
            send: Downstream response sink.
        Returns:
            None after releasing the upstream connection.
        """
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                await self.upstream.aclose()


def vision_probe(model: str) -> dict[str, object]:
    """Build a bounded inline image request for deployment verification.

    Args:
        model: Expected served alias.
    Returns:
        A one-image chat request.
    """
    data = BytesIO()
    Image.new("RGB", (64, 64), "red").save(data, format="PNG")
    url = "data:image/png;base64," + base64.b64encode(data.getvalue()).decode()
    content = [
        {"type": "text", "text": "Name the color."},
        {"type": "image_url", "image_url": {"url": url}},
    ]
    return {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "max_tokens": 8,
    }


class Engine:
    """Track discovery and successful vision probing for one deployment."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        profile: ModelServingProfile,
        timeouts: GatewayTimeouts,
    ) -> None:
        """Initialize verification state.

        Args:
            client: Authenticated internal HTTP client.
            profile: Immutable deployed profile.
            timeouts: Discovery timeout and monitor cadence.
        Returns:
            None after initialization.
        """
        self.timeouts = timeouts
        self.client = client
        self.profile = profile
        self.vision_verified = False
        self.available = False

    async def models(self) -> list[dict[str, object]]:
        """Look up only the configured upstream model.

        Returns:
            Matching model cards, empty if discovery returned no match.
        """
        response = await self.client.get("/v1/models", timeout=self.timeouts.discovery)
        response.raise_for_status()
        return [
            card for card in response.json()["data"] if card["id"] == self.profile.model
        ]

    async def refresh(self) -> None:
        """Refresh readiness and verify configured image support after discovery.

        Returns:
            None after recording the latest result.
        """
        try:
            self.available = bool(await self.models())
            if not self.available:
                self.vision_verified = False
            elif self.profile.inputs == "text-image" and not self.vision_verified:
                self.available = False
                response = await self.client.post(
                    "/v1/chat/completions", json=vision_probe(self.profile.model)
                )
                response.raise_for_status()
                self.vision_verified = bool(response.json()["choices"])
                self.available = self.vision_verified
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            self.available = False
            self.vision_verified = False

    async def monitor(self) -> None:
        """Run deployment probes independently of public requests.

        Returns:
            Runs until the application lifespan cancels the task.
        """
        while True:
            await self.refresh()
            await anyio.sleep(self.timeouts.probe_interval)
