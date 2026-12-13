"""Probe the pinned upstream and relay its responses with bounded I/O."""

import base64
import json
import logging
from collections.abc import AsyncIterator
from io import BytesIO

import anyio
import httpx
from PIL import Image
from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

from inference_gateway.config.gateway import GatewayTimeouts
from inference_gateway.observability.events import emit
from inference_gateway.profiles.models import (
    ModelServingProfile,
    NvidiaModelServingProfile,
)

from .errors import upstream_reason
from .stream_stats import (
    FRAME_END,
    MAX_FRAME,
    StreamStats,
)


def usage_only(frame: bytes) -> bool:
    """Identify a final usage-only SSE event, preserving malformed and error frames.

    Args:
        frame: One complete SSE frame including delimiters.
    Returns:
        True for an empty choice list with usage and no error.
    """
    if len(frame) > MAX_FRAME or b'"usage"' not in frame:
        return False
    try:
        event = json.loads(
            b"\n".join(
                line[5:] for line in frame.splitlines() if line.startswith(b"data:")
            )
        )
    except (ValueError, RecursionError):
        return False
    return (
        isinstance(event, dict)
        and event.get("choices") == []
        and isinstance(event.get("usage"), dict)
        and "error" not in event
    )


class UpstreamStream(StreamingResponse):
    """Own the upstream response until the downstream finishes or disconnects."""

    def __init__(
        self, response: httpx.Response, stats: StreamStats, hide_usage: bool = False
    ) -> None:
        """Forward SSE bytes as they arrive.

        Args:
            response: An open upstream response.
            stats: Request-specific stream observer.
            hide_usage: Suppress internally requested usage-only events.
        Returns:
            None after binding the source stream.
        """
        self.hide_usage = hide_usage
        self.stats = stats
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
            pending = bytearray()
            async for chunk in self.upstream.aiter_bytes():
                self.stats.feed(chunk)
                if not self.hide_usage:
                    yield chunk
                    continue
                pending.extend(chunk)
                consumed = 0
                for boundary in FRAME_END.finditer(pending):
                    frame = bytes(pending[consumed : boundary.end()])
                    consumed = boundary.end()
                    if not usage_only(frame):
                        yield frame
                del pending[:consumed]
                if len(pending) > MAX_FRAME:
                    yield bytes(pending)
                    pending.clear()
            if pending:
                yield bytes(pending)
            if self.stats.diagnostics.outcome is None:
                self.stats.diagnostics.outcome = "incomplete_stream"
        except httpx.HTTPError as exc:
            self.stats.diagnostics.outcome = "upstream_interrupted"
            self.stats.diagnostics.reason = upstream_reason(exc)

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
        self.target = (
            "nvidia" if isinstance(profile, NvidiaModelServingProfile) else "apple"
        )
        self.last_ready: bool | None = None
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
            card
            for card in response.json()["data"]
            if card["id"] == self.profile.served_model_name
        ]

    async def refresh(self) -> None:
        """Refresh readiness and verify configured image support after discovery.

        Returns:
            None after recording the latest result.
        """
        reason = "model_not_ready"
        try:
            self.available = bool(await self.models())
            if not self.available:
                self.vision_verified = False
            elif self.profile.inputs == "text-image" and not self.vision_verified:
                self.available = False
                response = await self.client.post(
                    "/v1/chat/completions",
                    json=vision_probe(self.profile.served_model_name),
                )
                response.raise_for_status()
                self.vision_verified = bool(response.json()["choices"])
                self.available = self.vision_verified
        except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
            reason = upstream_reason(exc)
            self.available = False
            self.vision_verified = False

        if self.available != self.last_ready:
            emit(
                "model_ready" if self.available else "model_unavailable",
                logging.INFO if self.available else logging.WARNING,
                model=self.profile.served_model_name,
                target=self.target,
                reason=None if self.available else reason,
            )
            self.last_ready = self.available

    async def monitor(self) -> None:
        """Run deployment probes independently of public requests.

        Returns:
            Runs until the application lifespan cancels the task.
        """
        while True:
            await self.refresh()
            await anyio.sleep(self.timeouts.probe_interval)
