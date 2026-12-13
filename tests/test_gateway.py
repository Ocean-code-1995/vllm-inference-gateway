"""Exercise the authenticated HTTP contract against a controllable upstream."""

import asyncio
import json
import tempfile
import unittest
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import patch

import httpx
from starlette.types import Message

from inference_gateway.access.credentials import manage
from inference_gateway.access.grants import SCOPES, Account, Key
from inference_gateway.access.store import check_store
from inference_gateway.api.inference.app import create_app
from inference_gateway.api.inference.request_diagnostics import RequestDiagnostics
from inference_gateway.api.inference.stream_stats import StreamStats
from inference_gateway.api.inference.upstream import vision_probe
from inference_gateway.config.gateway import (
    LEGACY_POLICY,
    AdmissionLimits,
    GatewayTimeouts,
)
from inference_gateway.observability.terminal import render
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
        self.usage = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        """Emit bytes in separate phases.

        Yields:
            A content delta followed by a delayed terminal marker.
        """
        yield b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n'
        await self.finish.wait()
        if self.fail_read:
            raise httpx.ReadTimeout("upstream read timed out")
        if self.usage:
            yield b'data: {"choices":[],"us'
            yield b'age":{"completion_tokens":1}}\n\n'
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
            check_store(self.keys)
        self.policy = Account(
            account="test", owner="tester", scopes=SCOPES, models=["org/model"]
        )
        manage(self.keys, "test", "create", policy=self.policy)
        self.grant=Key(account="test",name="test",days=1,scopes=SCOPES,models=["org/model"])
        self.token = str(manage(self.keys, "test", "issue", key=self.grant)["secret"])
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
        limits: AdmissionLimits = LEGACY_POLICY.admission,
        timeouts: GatewayTimeouts = LEGACY_POLICY.timeouts,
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
            "model": "org/checkpoint-weights",
            "public-model-name": self.alias,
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
            return httpx.Response(200, json={"tokens": [10, 11], "count": 2})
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
                    content=b"x" * (LEGACY_POLICY.admission.body_bytes + 1),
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
        manage(self.keys, "test", "revoke", self.token.split(".")[0][3:])
        response = await self.client.post(
            route, headers=self.headers, json=self.payload
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json()["request_id"], response.headers["x-request-id"]
        )
        self.assertFalse(self.calls)

    async def test_public_name_is_used_for_discovery_readiness_and_requests(
        self,
    ) -> None:
        """Verify public discovery and reject a private checkpoint ID on client routes.

        Returns:
            None after the public name resolves and private names are rejected.
        """
        await self.app.state.engine.refresh()
        models = await self.client.get("/v1/models", headers=self.headers)
        self.assertEqual([card["id"] for card in models.json()["data"]], [self.alias])
        self.assertEqual((await self.client.get("/readyz")).json()["model"], self.alias)
        for route in ("/v1/chat/completions", "/gateway/v1/token-count"):
            response = await self.client.post(
                route, json=self.payload, headers=self.headers
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(json.loads(self.calls[-1].content)["model"], self.alias)
            rejected = await self.client.post(
                route,
                headers=self.headers,
                json={**self.payload, "model": "org/checkpoint-weights"},
            )
            self.assertEqual(rejected.status_code, 400)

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
            self.assertEqual(
                json.loads(self.calls[-1].content), {"max_tokens": 254, **body}
            )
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

    async def test_disconnect_after_done_preserves_completed_log(self) -> None:
        """Disconnect after receiving DONE but before the final ASGI body event.

        Returns:
            None once the gateway records exactly one completed outcome.
        """
        requests: asyncio.Queue[Message] = asyncio.Queue()
        requests.put_nowait(
            {
                "type": "http.request",
                "body": json.dumps({**self.payload, "stream": True}).encode(),
            }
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
        self.delayed.finish.set()
        done_received = asyncio.Event()

        async def send(event: Message) -> None:
            """Deliver DONE and let the admission monitor process the disconnect.

            Args:
                event: Outgoing ASGI response event.
            Returns:
                None for preceding events. The disconnect cancels the DONE send.
            """
            if b"[DONE]" in event.get("body", b""):
                done_received.set()
                requests.put_nowait({"type": "http.disconnect"})
                await asyncio.Event().wait()

        with self.assertLogs("inference_gateway.events") as captured:
            await asyncio.wait_for(self.app(scope, requests.get, send), 2)
        self.assertTrue(done_received.is_set())
        self.assertTrue(self.delayed.closed.is_set())
        records = [json.loads(record.getMessage()) for record in captured.records]
        self.assertEqual(
            [r["outcome"] for r in records if r["event"] == "chat_finished"],
            ["completed"],
        )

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
            if len(self.calls) == 4:
                break
            await asyncio.sleep(0.01)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(sum(call.url.path == "/tokenize" for call in self.calls), 2)
        with self.assertLogs("inference_gateway.events", level="WARNING") as rejected:
            response = await self.client.post(
                route, json=self.payload, headers=self.headers
            )
        self.assertEqual(response.status_code, 429)
        self.assertEqual(
            json.loads(rejected.records[0].getMessage())["reason"], "concurrency_limit"
        )
        self.assertEqual(response.json()["error"]["reason"], "concurrency_limit")
        self.assertNotIn("Retry-After", response.headers)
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
        with self.assertLogs("inference_gateway.events", level="WARNING") as limited:
            response = await self.client.get("/v1/models", headers=self.headers)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(
            json.loads(limited.records[0].getMessage())["reason"], "rate_limit"
        )
        other = {
            "Authorization": "Bearer "
            + str(manage(self.keys, "test", "issue", key=self.grant)["secret"])
        }
        self.assertEqual(
            (await self.client.get("/v1/models", headers=other)).status_code, 200
        )

    async def test_rate_limit_reports_remaining_window(self) -> None:
        """Check retry timing with a deterministic clock at the rolling boundary.

        Returns:
            None once the same request succeeds after the advertised delay.
        """
        await self.configure("text", limits=LEGACY_POLICY.admission.model_copy(update={"requests_per_minute": 1}))
        with patch("inference_gateway.api.inference.admission.time") as clock:
            clock.monotonic.return_value = 100
            await self.client.get("/v1/models", headers=self.headers)
            clock.monotonic.return_value = 145.4
            response = await self.client.get("/v1/models", headers=self.headers)
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response.headers["Retry-After"], "15")
            error = response.json()
            self.assertEqual(error["request_id"], response.headers["x-request-id"])
            self.assertEqual(error["error"]["reason"], "rate_limit")
            self.assertEqual(error["error"]["code"], 429)
            clock.monotonic.return_value = 160.4
            self.assertEqual(
                (await self.client.get("/v1/models", headers=self.headers)).status_code,
                200,
            )

    async def test_public_failure_reasons(self) -> None:
        """Distinguish validation, authorization and upstream failures safely.

        Returns:
            None once clients can identify each recovery action from the response.
        """
        route = "/v1/chat/completions"
        unauth = await self.client.post(route, json=self.payload)
        self.assertEqual(unauth.headers["WWW-Authenticate"], "Bearer")
        self.assertEqual(unauth.json()["error"]["reason"], "invalid_key")
        invalid = await self.client.post(
            route,
            headers=self.headers,
            json={**self.payload, "max_tokens": "private-value"},
        )
        self.assertEqual(invalid.json()["error"]["reason"], "invalid_request")
        self.assertIn("max_tokens", invalid.json()["error"]["message"])
        self.assertNotIn("private-value", invalid.text)
        unknown = await self.client.post(
            route, headers=self.headers, json={**self.payload, "model": "private-name"}
        )
        self.assertEqual(unknown.json()["error"]["reason"], "unknown_model")
        self.status = 429
        busy = await self.client.post(route, headers=self.headers, json=self.payload)
        self.assertEqual(busy.json()["error"]["reason"], "upstream_busy")
        self.assertNotIn("Retry-After", busy.headers)
        self.timeout = True
        timeout = await self.client.post(route, headers=self.headers, json=self.payload)
        self.assertEqual(timeout.json()["error"]["reason"], "upstream_timeout")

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

    async def test_startup_without_grants(self) -> None:
        """Serve probes but deny inference until a key is issued.

        Returns:
            None after testing revocation and live provisioning in one lifespan.
        """
        manage(self.keys, "test", "revoke", self.token.split(".")[0][3:])
        async with self.app.router.lifespan_context(self.app):
            self.assertEqual((await self.client.get("/healthz")).status_code, 200)
            for path in ("/v1/chat/completions", "/gateway/v1/token-count"):
                response = await self.client.post(path, headers=self.headers, json=self.payload)
                self.assertEqual(response.status_code, 401)
            self.assertEqual((await self.client.get("/v1/models")).status_code, 401)
            issued = manage(self.keys, "test", "issue", key=self.grant)
            response = await self.client.get("/v1/models", headers={"Authorization": "Bearer " + str(issued["secret"])})
            self.assertEqual(response.status_code, 200)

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

    def test_fragmented_usage_and_terminal_format(self) -> None:
        """Observe fragmented frames and render severity only in color mode.

        Returns:
            None once the metrics and terminal output match expectations.
        """
        diagnostics = RequestDiagnostics("test-id", "apple", self.alias)
        observer = StreamStats(diagnostics)
        wire = (
            b'data: {"choices":[{"delta":{"content":"hi"}}]}\r\n\r\n'
            b'data: {"usage":{"completion_tokens":9}}\r\n\r\ndata: [DONE]\r\n\r\n'
        )
        for byte in wire:
            observer.feed(bytes([byte]))
        self.assertEqual(diagnostics.outcome, "completed")
        self.assertEqual(diagnostics.output_tokens, 9)
        self.assertIsNotNone(diagnostics.first_text_ms)
        line = json.dumps(
            {"service": "inference_gateway", "event": "model_ready", "level": "INFO"}
        )
        self.assertIn("\x1b[32m", render(line, True))
        self.assertNotIn("\x1b", render(line, False))
        self.assertEqual(render("engine started", True), "engine started")

    async def test_one_safe_final_event_per_request(self) -> None:
        """Exercise rejected, interrupted, successful and unexpected outcomes.

        Returns:
            None after checking safe terminal fields and public responses.
        """
        route = "/v1/chat/completions"
        self.payload["messages"] = [{"role": "user", "content": "secret prompt marker"}]
        with self.assertLogs("inference_gateway.events") as captured:
            invalid = await self.client.post(
                route, headers={"Authorization": "Bearer private-marker"}
            )
            self.incomplete = True
            broken = await self.client.post(
                route, json={**self.payload, "stream": True}, headers=self.headers
            )
            success = await self.client.post(
                route, json=self.payload, headers=self.headers
            )
            with patch.object(
                self.app.state.engine.client,
                "send",
                side_effect=RuntimeError("secret exception marker"),
            ):
                failure = await self.client.post(
                    route, json=self.payload, headers=self.headers
                )
        records = [json.loads(r.getMessage()) for r in captured.records]
        finals = [r for r in records if r["event"] == "chat_finished"]
        self.assertEqual(
            [r["request_id"] for r in finals],
            [r.headers["x-request-id"] for r in (invalid, broken, success, failure)],
        )
        self.assertEqual(
            [r["outcome"] for r in finals],
            ["rejected", "incomplete_stream", "completed", "internal_error"],
        )
        self.assertIn("stack", finals[-1])
        self.assertEqual(failure.status_code, 500)
        for value in (
            self.token,
            "secret prompt marker",
            "private-marker",
            "secret exception marker",
        ):
            self.assertNotIn(value, str(records))
            self.assertNotIn(value, failure.text)

    async def test_custom_gateway_policy(self) -> None:
        """Apply nondefault operational settings through the HTTP boundary.

        Returns:
            None once the actual upstream timeout and client limits match the policy.
        """
        await self.configure(
            "text",
            limits=LEGACY_POLICY.admission.model_copy(update={"body_bytes": 64, "requests_per_minute": 2}),
            timeouts=LEGACY_POLICY.timeouts.model_copy(update={"discovery": 1.5}),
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
        invalid = await self.client.post(
            route, json=vision_probe(self.alias), headers=self.headers
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertFalse(self.calls)
        result = await self.client.post(
            route, json={**payload, "max_tokens": 256}, headers=self.headers
        )
        self.assertEqual(result.json(), {"prompt_tokens": 2})
        self.assertEqual(self.calls[-1].url.path, "/tokenize")
        self.assertEqual(json.loads(self.calls[-1].content), payload)

    async def test_access_denied_before_private_calls(self) -> None:
        """Prevent a narrowed credential from using the parent's broader rights.

        Returns:
            None after checking scope, model, missing policy and account removal.
        """
        key = self.grant.model_copy(update={"scopes": frozenset({"models:read"})})
        token = manage(self.keys, "test", "issue", key=key)["secret"]
        headers = {"Authorization": f"Bearer {token}"}
        for path in ("/v1/chat/completions", "/gateway/v1/token-count"):
            response = await self.client.post(path, headers=headers, content=b"invalid")
            self.assertEqual(response.status_code, 403)
            self.assertNotIn(str(token), response.text)
        self.assertFalse(self.calls)
        narrowed = self.policy.model_copy(update={"scopes": frozenset({"models:read"})})
        manage(self.keys, "test", "update", policy=narrowed)
        denied = await self.client.post(
            "/v1/chat/completions", headers=self.headers, json=self.payload
        )
        self.assertEqual(denied.status_code, 403)
        with self.assertRaises(ValueError):
            manage(self.keys, "test", "issue", key=self.grant)
        self.assertFalse(self.calls)
        (self.keys / "access.sqlite3").rename(self.keys / "offline")
        self.assertEqual(
            (await self.client.get("/v1/models", headers=headers)).status_code, 503
        )

    async def test_output_limits_and_accounting(self) -> None:
        """Bound output and reconcile both public stream modes against one budget.

        Returns:
            None after confirming only trusted usage is charged on completion.
        """
        from inference_gateway.access.usage import report

        policy = self.policy.model_copy(update={"daily": 10})
        manage(self.keys, "test", "update", policy=policy)
        route = "/v1/chat/completions"
        for ceiling in (255, 10000):
            error = await self.client.post(
                route,
                headers=self.headers,
                json={**self.payload, "max_tokens": ceiling},
            )
            self.assertEqual(error.status_code, 400)
        self.assertFalse(any(c.url.path == route for c in self.calls))
        self.delayed.finish.set()
        self.delayed.usage = True
        for visible in (False, True):
            result = await self.client.post(
                route,
                headers=self.headers,
                json={
                    **self.payload,
                    "stream": True,
                    "stream_options": {"include_usage": visible},
                    "max_tokens": 4,
                },
            )
            self.assertEqual(result.status_code, 200)
            self.assertEqual(b"completion_tokens" in result.content, visible)
            self.assertTrue(result.content.endswith(b"[DONE]\n\n"))
            self.assertTrue(
                json.loads(self.calls[-1].content)["stream_options"]["include_usage"]
            )
        self.assertEqual(report(self.keys.parent / "usage")[0]["charged"], 6)
        other = manage(self.keys, "test", "issue", key=self.grant)["secret"]
        denied = await self.client.post(
            route,
            headers={"Authorization": f"Bearer {other}"},
            json={**self.payload, "max_tokens": 3},
        )
        self.assertEqual(denied.status_code, 429)
        self.assertEqual(denied.json()["error"]["reason"], "token_budget")
        self.assertEqual(self.calls[-1].url.path, "/tokenize")

    async def test_shared_slots(self) -> None:
        """Exercise account-wide and deployment-wide pressure across two credentials.

        Returns:
            None after distinguishing busy statuses and checking slot release.
        """
        route = "/v1/chat/completions"
        other = manage(self.keys, "test", "issue", key=self.grant)["secret"]
        headers = {"Authorization": f"Bearer {other}"}
        await self.configure(
            "text",
            limits=LEGACY_POLICY.admission.model_copy(
                update={"max_active_generations": 1}
            ),
        )
        task = asyncio.create_task(
            self.client.post(
                route, json={**self.payload, "stream": True}, headers=self.headers
            )
        )
        try:
            for _ in range(100):
                if len(self.calls) >= 2:
                    break
                await asyncio.sleep(0.01)
            self.assertEqual(
                (
                    await self.client.post(route, json=self.payload, headers=headers)
                ).status_code,
                503,
            )
            manage(
                self.keys,
                "test",
                "update",
                policy=self.policy.model_copy(update={"concurrent": 1}),
            )
            self.assertEqual(
                (
                    await self.client.post(route, json=self.payload, headers=headers)
                ).status_code,
                429,
            )
            self.assertEqual(
                (
                    await self.client.post(
                        "/gateway/v1/token-count", json=self.payload, headers=headers
                    )
                ).status_code,
                429,
            )
        finally:
            self.delayed.finish.set()
            await task
        self.assertEqual(
            (
                await self.client.post(route, json=self.payload, headers=headers)
            ).status_code,
            200,
        )
