"""Exercise discovery and streaming on the configured loopback gateway."""

import asyncio
import json
import os
import time
from pathlib import Path

import httpx

from inference_gateway.config.loader import load_connection

STREAM_TIMEOUT = 90


async def smoke_stream(root: Path) -> None:
    """Check streaming independently of model configuration and runtime availability.

    Args:
        root: Installation containing the optional gateway port override.
    Returns:
        None after multiple content chunks and a terminal event. Errors omit response bodies.
    """
    token = os.environ.get("GATEWAY_API_KEY")
    if not token or not token.isascii() or not token.isprintable() or " " in token:
        raise ValueError("Set GATEWAY_API_KEY to an issued client credential.")
    try:
        url = load_connection(root).base_url
    except ValueError:
        raise ValueError(
            "Check GATEWAY_PORT. Use a port between 1 and 65535."
        ) from None
    async with httpx.AsyncClient(
        base_url=url, trust_env=False, headers={"Authorization": f"Bearer {token}"}
    ) as client:
        try:
            response = await asyncio.wait_for(client.get("/v1/models"), timeout=5)
            response.raise_for_status()
            models = response.json()["data"]
            if not models:
                raise ValueError("No visible model. Check readiness and model grants.")
            model = models[0]["id"]
            print(f"Testing streaming with {model}", flush=True)
            started = time.monotonic()
            chunks = await asyncio.wait_for(
                stream_chunks(client, model), timeout=STREAM_TIMEOUT
            )
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            hint = {
                401: "Check GATEWAY_API_KEY.",
                403: "Check model and scope grants.",
                429: "Check rate and token limits.",
                503: "Check model readiness and available capacity.",
            }.get(code, "Check the gateway logs.")
            raise ValueError(f"HTTP {code}. {hint}") from None
        except (asyncio.TimeoutError, httpx.TimeoutException):
            raise ValueError(
                "Timed out waiting for the gateway. Check readiness and logs."
            ) from None
        except (httpx.HTTPError, UnicodeError):
            raise ValueError(
                f"Request failed at {url}. Check the listener and credentials."
            ) from None
        except (json.JSONDecodeError, KeyError, TypeError, IndexError, AttributeError):
            raise ValueError("Invalid discovery or streaming response.") from None
    print("".join(chunks))
    print(
        f"PASS: {len(chunks)} content chunks and [DONE] in {time.monotonic() - started:.2f}s"
    )


async def stream_chunks(client: httpx.AsyncClient, model: str) -> list[str]:
    """Collect complete text deltas and require an explicit stream terminator.

    Args:
        client: Authenticated loopback HTTP client.
        model: Public model name returned by discovery.
    Returns:
        At least two nonempty content chunks. Raises ValueError on an incomplete stream.
    """
    payload = {
        "model": model,
        "messages": [
            {"role": "user", "content": "Count from one to five, with commas."}
        ],
        "stream": True,
        "max_tokens": 64,
        "temperature": 0,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    chunks = []
    async with client.stream(
        "POST",
        "/v1/chat/completions",
        json=payload,
        headers={"Accept": "text/event-stream"},
        timeout=STREAM_TIMEOUT,
    ) as response:
        response.raise_for_status()
        if (
            response.headers.get("content-type", "").split(";")[0].strip().lower()
            != "text/event-stream"
        ):
            raise ValueError("Expected a text/event-stream response.")
        async for line in response.aiter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                if len(chunks) < 2:
                    raise ValueError(
                        f"Expected multiple nonempty content chunks, received {len(chunks)}."
                    )
                return chunks
            event = json.loads(data)
            if "error" in event:
                raise ValueError(
                    "Gateway returned a streaming error. Check gateway logs."
                )
            for choice in event["choices"]:
                content = choice["delta"].get("content")
                if isinstance(content, str) and content:
                    chunks.append(content)
    raise ValueError("Stream closed before [DONE].")
