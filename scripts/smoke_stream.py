"""Check streamed chat completions from the running local gateway."""

import json
import os
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from inference_gateway.config.loader import load_connection


def smoke_stream() -> None:
    """Stream a chat request against the first advertised local model.

    Returns:
        None after multiple content chunks and the terminal event are received.
    """
    settings = load_connection(Path(__file__).resolve().parents[1])
    api = f"{settings.base_url}/v1"
    token = os.environ.get("GATEWAY_API_KEY")
    if not token:
        raise ValueError("Set GATEWAY_API_KEY to an issued client credential.")
    headers = {"Authorization": f"Bearer {token}"}
    with urlopen(Request(f"{api}/models", headers=headers), timeout=5) as response:
        models = json.load(response)["data"]
    if not models:
        raise ValueError("The gateway has no loaded model.")
    model = models[0]["id"]
    print(f"Testing streaming with {model}", flush=True)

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
    request = Request(
        f"{api}/chat/completions",
        json.dumps(payload).encode(),
        {**headers, "Content-Type": "application/json", "Accept": "text/event-stream"},
    )
    started = time.monotonic()
    chunks = []
    with urlopen(request, timeout=90) as response:
        if response.headers.get_content_type() != "text/event-stream":
            raise ValueError("Expected a text/event-stream response.")
        for line in response:
            if time.monotonic() - started > 90:
                raise TimeoutError("Streaming check exceeded 90 seconds.")
            if not line.startswith(b"data:"):
                continue
            data = line[5:].strip()
            if data == b"[DONE]":
                break
            event = json.loads(data)
            if "error" in event:
                raise ValueError(
                    f"Gateway returned a streaming error: {event['error']}"
                )
            for choice in event["choices"]:
                content = choice["delta"].get("content")
                if content:
                    chunks.append(content)
        else:
            raise ValueError("Stream closed before [DONE].")

    if len(chunks) < 2:
        raise ValueError(
            f"Expected multiple nonempty content chunks, received {len(chunks)}."
        )
    print("".join(chunks))
    print(
        f"PASS: {len(chunks)} content chunks and [DONE] in {time.monotonic() - started:.2f}s"
    )


if __name__ == "__main__":
    try:
        smoke_stream()
    except HTTPError as exc:
        sys.exit(f"Streaming check failed: HTTP {exc.code} from {exc.url}")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"Streaming check failed: {exc}")
