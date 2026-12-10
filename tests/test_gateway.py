"""Exercise the authenticated HTTP contract against a controllable upstream."""

import asyncio
import json
import tempfile
import unittest
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
from starlette.types import Message

from inference_gateway.api.app import create_app
from inference_gateway.api.auth import issue, require_keys, revoke
from inference_gateway.api.settings import AdmissionLimits, GatewayTimeouts
from inference_gateway.api.upstream import vision_probe
from inference_gateway.profiles.models import parse_profile


class DelayedStream(httpx.AsyncByteStream):
    """Emit one SSE delta and wait for permission to finish."""

    def __init__(self) -> None:
        """Create synchronization flags.

        Returns:
            None after stream setup.
        """
        self.finish = asyncio.Event()
        self.closed = asyncio.Event()
        self.fail_read = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        """Emit bytes in separate phases.

        Yields:
            A content delta followed by a delayed terminal marker.
        """
        yield b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n'
        await self.finish.wait()
        if self.fail_read:
            raise httpx.ReadTimeout("upstream read timed out")
        yield b"data: [DONE]\n\n"

    async def aclose(self) -> None:
        """Record upstream cancellation or normal completion.

        Returns:
            None after marking the stream closed.
        """
        self.closed.set()


class GatewayTests(unittest.IsolatedAsyncioTestCase):
    """Black-box tests through FastAPI and its admission middleware."""

    async def asyncSetUp(self) -> None:
        """Create a fresh key store, deployment and fake engine.

        Returns:
            None after constructing both transports.
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.keys = Path(tmp.name) / "keys"
        with self.assertRaises(ValueError):
            require_keys(self.keys)
        self.token = issue(self.keys)
        self.headers = {"authorization": "Bearer " + self.token}
        self.calls: list[httpx.Request] = []
        self.alias = "org/model"
        self.payload = {
            "model": self.alias,
            "messages": [{"role": "user", "content": "hello"}],
        }
        self.delayed = DelayedStream()
        self.status = 200
        self.timeout = False
        self.incomplete = False
        await self.configure("text")

    async def configure(
        self,
        inputs: str,
        *,
        limits: AdmissionLimits = AdmissionLimits(),
        timeouts: GatewayTimeouts = GatewayTimeouts(),
    ) -> None:
        """Set up a profile with a given input mode.

        Args:
            inputs: Text or image deployment selection.
            limits: Admission policy for this fixture.
            timeouts: Timing policy for this fixture.
        Returns:
            None after mounting the ASGI transport.
        """
        settings = {
            "model": self.alias,
            "revision": "a" * 40,
            "inputs": inputs,
            "max-model-len": 256,
        }
        if inputs == "text-image":
            settings["images-per-request"] = 1
        upstream = httpx.AsyncClient(
            base_url="http://engine", transport=httpx.MockTransport(self.handle)
        )
        self.addAsyncCleanup(upstream.aclose)
        self.app = create_app(
            parse_profile(settings, "apple"),
            self.keys,
            upstream,
            limits=limits,
            timeouts=timeouts,
        )
        self.client = httpx.AsyncClient(
            base_url="http://gateway", transport=httpx.ASGITransport(app=self.app)
        )
        self.addAsyncCleanup(self.client.aclose)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        """Record traffic and implement the private model interface.

        Args:
            request: Request received by the fake engine.
        Returns:
            Discovery, completion or a controllable stream.
        """
        self.calls.append(request)
        if self.timeout:
            raise httpx.ReadTimeout("fake")
        if request.url.path == "/tokenize":
            return httpx.Response(self.status, json={"tokens": [10, 11], "count": 2})
        if request.url.path == "/v1/models":
            return httpx.Response(self.status, json={"data": [{"id": self.alias}]})
        if json.loads(request.content).get("stream"):
            if self.incomplete:
                return httpx.Response(
                    200,
                    content=b"data: partial\n\n",
                    headers={"content-type": "text/event-stream"},
                )
            return httpx.Response(
                200, stream=self.delayed, headers={"content-type": "text/event-stream"}
            )
        return httpx.Response(
            self.status, json={"choices": [{"message": {"content": "hello"}}]}
        )

    async def test_auth_and_request_bounds(self) -> None:
        """Reject missing, revoked, malformed and oversized inputs before dispatch.

        Returns:
            None once the expected response codes and private call counts match.
        """
        route = "/v1/chat/completions"
        self.assertEqual(
            (await self.client.post(route, content=b"invalid")).status_code, 401
        )
        self.assertEqual(
            (
                await self.client.post(
                    route,
                    headers=self.headers,
                    content=b"x" * (AdmissionLimits().body_bytes + 1),
                )
            ).status_code,
            413,
        )
        self.assertEqual(
            (
                await self.client.post(
                    route, headers=self.headers, json={"unknown": True}
                )
            ).status_code,
            400,
        )
        self.assertEqual(
            (
                await self.client.post(
                    route, headers=self.headers, json=vision_probe(self.alias)
                )
            ).status_code,
            400,
        )
        revoke(self.keys, self.token.split(".")[0][3:])
        response = await self.client.post(
            route, headers=self.headers, json=self.payload
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json()["request_id"], response.headers["x-request-id"]
        )
        self.assertFalse(self.calls)

    async def test_discovery_vision_and_errors(self) -> None:
        """Expose capabilities only after a real image probe and preserve message order.

        Returns:
            None after exercising text, images and unavailable upstreams.
        """
        route = "/v1/chat/completions"
        self.assertEqual(
            (
                await self.client.post(route, json=self.payload, headers=self.headers)
            ).status_code,
            200,
        )
        await self.configure("text-image")
        path = "/gateway/v1/models/org/model/capabilities"
        self.assertEqual(
            (await self.client.get(path, headers=self.headers)).json()["inputs"],
            ["text"],
        )
        before = len(self.calls)
        self.assertEqual((await self.client.get("/readyz")).status_code, 503)
        self.assertEqual(len(self.calls), before)
        await self.app.state.engine.refresh()
        self.assertEqual((await self.client.get("/readyz")).status_code, 200)
        self.assertEqual(
            (await self.client.get(path, headers=self.headers)).json()["inputs"],
            ["text", "image"],
        )
        for body in [self.payload, vision_probe(self.alias)]:
            response = await self.client.post(route, json=body, headers=self.headers)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(json.loads(self.calls[-1].content), body)
        invalid = {
            **self.payload,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": "https://example.invalid/a.png"},
                        }
                    ],
                }
            ],
        }
        count = len(self.calls)
        self.assertEqual(
            (
                await self.client.post(route, json=invalid, headers=self.headers)
            ).status_code,
            400,
        )
        self.assertEqual(len(self.calls), count)
        self.timeout = True
        await self.app.state.engine.refresh()
        self.assertEqual((await self.client.get("/readyz")).status_code, 503)
        self.assertEqual(
            (
                await self.client.post(route, json=self.payload, headers=self.headers)
            ).status_code,
            503,
        )
        self.timeout = False
        await self.app.state.engine.refresh()
        self.assertEqual((await self.client.get("/readyz")).status_code, 200)
        self.status = 500
        self.assertEqual(
            (
                await self.client.post(route, json=self.payload, headers=self.headers)
            ).status_code,
            503,
        )

    async def test_visible_stream_and_disconnect(self) -> None:
        """Observe a downstream delta before completion and cancel one active request.

        Returns:
            None after verifying release of the connection and admission slot.
        """
        requests: asyncio.Queue[Message] = asyncio.Queue()
        responses: asyncio.Queue[Message] = asyncio.Queue()
        payload = {**self.payload, "stream": True}
        requests.put_nowait(
            {"type": "http.request", "body": json.dumps(payload).encode()}
        )
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/v1/chat/completions",
            "scheme": "http",
            "query_string": b"",
            "headers": [
                (b"authorization", self.headers["authorization"].encode()),
                (b"content-type", b"application/json"),
            ],
        }
        task = asyncio.create_task(self.app(scope, requests.get, responses.put))
        self.assertEqual((await asyncio.wait_for(responses.get(), 2))["status"], 200)
        delta = await asyncio.wait_for(responses.get(), 2)
        self.assertIn(b'"hi"', delta["body"])
        self.assertFalse(self.delayed.closed.is_set())
        requests.put_nowait({"type": "http.disconnect"})
        await asyncio.wait_for(task, 2)
        self.assertTrue(self.delayed.closed.is_set())
        self.incomplete = True
        response = await self.client.post(
            "/v1/chat/completions", json=payload, headers=self.headers
        )
        self.assertEqual(response.content, b"data: partial\n\n")

    async def test_rate_and_concurrency(self) -> None:
        """Bound each client's active requests and rolling request count.

        Returns:
            None after proving quotas release and client isolation.
        """
        route = "/v1/chat/completions"
        streams = [
            asyncio.create_task(
                self.client.post(
                    route, json={**self.payload, "stream": True}, headers=self.headers
                )
            )
            for _ in range(2)
        ]
        for _ in range(100):
            if len(self.calls) == 2:
                break
            await asyncio.sleep(0.01)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(
            (
                await self.client.post(route, json=self.payload, headers=self.headers)
            ).status_code,
            429,
        )
        self.delayed.finish.set()
        for result in await asyncio.gather(*streams):
            self.assertTrue(result.content.endswith(b"[DONE]\n\n"))
        self.timeout = True
        self.assertEqual(
            (
                await self.client.post(route, json=self.payload, headers=self.headers)
            ).status_code,
            503,
        )
        self.timeout = False
        self.assertEqual(
            (
                await self.client.post(route, json=self.payload, headers=self.headers)
            ).status_code,
            200,
        )
        for _ in range(56):
            self.assertEqual(
                (await self.client.get("/v1/models", headers=self.headers)).status_code,
                200,
            )
        self.assertEqual(
            (await self.client.get("/v1/models", headers=self.headers)).status_code, 429
        )
        other = {"Authorization": "Bearer " + issue(self.keys)}
        self.assertEqual(
            (await self.client.get("/v1/models", headers=other)).status_code, 200
        )

    async def test_invalid_images_never_reach_inference(self) -> None:
        """Reject invalid type, bytes, pixel size, and count on a verified deployment.

        Returns:
            None after verifying the upstream call count for each rejected image.
        """
        from base64 import b64encode
        from io import BytesIO

        from PIL import Image

        await self.configure("text-image")
        await self.app.state.engine.refresh()
        image = BytesIO()
        Image.new("L", (2001, 2000)).save(image, format="PNG")
        large = "data:image/png;base64," + b64encode(image.getvalue()).decode()
        valid = vision_probe(self.alias)
        message = valid["messages"]
        assert isinstance(message, list)
        valid_url = message[0]["content"][1]["image_url"]["url"]
        cases = [
            [valid_url.replace("image/png", "image/jpeg")],
            ["data:image/jpeg;base64,invalid!"],
            [large],
            [valid_url, valid_url],
        ]
        before = len(self.calls)
        for urls in cases:
            content = [{"type": "image_url", "image_url": {"url": url}} for url in urls]
            body = {**self.payload, "messages": [{"role": "user", "content": content}]}
            response = await self.client.post(
                "/v1/chat/completions", json=body, headers=self.headers
            )
            self.assertEqual(response.status_code, 400)
        self.assertEqual(len(self.calls), before)

    async def test_startup_requires_a_client_key(self) -> None:
        """Refuse service startup with an empty verifier directory.

        Returns:
            None after checking the actual application lifespan.
        """
        revoke(self.keys, self.token.split(".")[0][3:])
        with self.assertRaisesRegex(ValueError, "make key-issue"):
            async with self.app.router.lifespan_context(self.app):
                self.fail("Startup accepted an empty verifier directory")

    async def test_timeout_after_first_delta(self) -> None:
        """Keep partial output and release the upstream after a midstream timeout.

        Returns:
            None after confirming a later chat can proceed.
        """
        self.delayed.fail_read = True
        self.delayed.finish.set()
        route = "/v1/chat/completions"
        response = await self.client.post(
            route, json={**self.payload, "stream": True}, headers=self.headers
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'"hi"', response.content)
        self.assertNotIn(b"[DONE]", response.content)
        self.assertTrue(self.delayed.closed.is_set())
        self.assertEqual(
            (
                await self.client.post(route, json=self.payload, headers=self.headers)
            ).status_code,
            200,
        )

    async def test_custom_gateway_policy(self) -> None:
        """Apply nondefault operational settings through the HTTP boundary.

        Returns:
            None once the actual upstream timeout and client limits match the policy.
        """
        await self.configure(
            "text",
            limits=AdmissionLimits(body_bytes=64, requests_per_minute=2),
            timeouts=GatewayTimeouts(discovery=1.5),
        )
        response = await self.client.get("/v1/models", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.calls[-1].extensions["timeout"]["read"], 1.5)
        response = await self.client.post(
            "/v1/chat/completions", content=b"x" * 65, headers=self.headers
        )
        self.assertEqual(response.status_code, 413)
        response = await self.client.get("/v1/models", headers=self.headers)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(
            response.headers["x-request-id"], response.json()["request_id"]
        )
        self.assertEqual(len(self.calls), 1)

    async def test_token_count_uses_private_chat_template(self) -> None:
        """Verify authenticated, validated counting with the same prompt used for chat.

        Returns:
            None after checking dispatch, template settings and the public result.
        """
        route = "/gateway/v1/token-count"
        payload = {**self.payload, "chat_template_kwargs": {"enable_thinking": False}}
        self.assertEqual((await self.client.post(route, json=payload)).status_code, 401)
        invalid = await self.client.post(route, json=vision_probe(self.alias), headers=self.headers)
        self.assertEqual(invalid.status_code, 400)
        self.assertFalse(self.calls)
        result = await self.client.post(route, json={**payload, "max_tokens": 256}, headers=self.headers)
        self.assertEqual(result.json(), {"prompt_tokens": 2})
        self.assertEqual(self.calls[-1].url.path, "/tokenize")
        self.assertEqual(json.loads(self.calls[-1].content), payload)
