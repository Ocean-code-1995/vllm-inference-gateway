"""Shared readiness and recovery policy for a local model deployment."""

import base64
import json
import time
import urllib.request
from pathlib import Path

import yaml

from inference_gateway.persistence import save_yaml, write_atomic
from inference_gateway.profiles.models import ModelServingProfile
from inference_gateway.runtime.contract import Runtime


def ready(model: str, base_url: str) -> bool:
    """Probe local health and model discovery.

    Args:
        base_url: HTTP origin of the owned service.
        model: Model ID expected in the server’s advertised models.

    Returns:
        True when both probes succeed and the expected model is listed.
    """
    try:
        with urllib.request.urlopen(f"{base_url}/health", timeout=2):
            pass
        with urllib.request.urlopen(f"{base_url}/v1/models", timeout=2) as response:
            return any(item["id"] == model for item in json.load(response)["data"])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def verify_image_request(model: str, timeout: float, base_url: str) -> None:
    """Submit an inline PNG through the local chat endpoint.

    Args:
        base_url: HTTP origin of the owned service.
        model: Served model ID to probe.
        timeout: HTTP timeout in seconds.

    Returns:
        None if the response contains a completion choice.
    """
    # A small generated RGB PNG keeps acceptance independent of outbound image URLs.
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        """Encode a length-prefixed PNG chunk with its checksum.

        Args:
            kind: Four-byte PNG chunk type.
            data: Chunk payload.

        Returns:
            The encoded chunk, including its length, type and CRC.
        """
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data))
        )

    size = 64
    pixels = (b"\0" + b"\xff\0\0" * size) * size
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(pixels))
        + chunk(b"IEND", b"")
    )
    url = "data:image/png;base64," + base64.b64encode(png).decode()
    content = [
        {"type": "text", "text": "Name the color."},
        {"type": "image_url", "image_url": {"url": url}},
    ]
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "max_tokens": 8,
    }
    request = urllib.request.Request(
        f"{base_url}/v1/chat/completions",
        json.dumps(payload).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if not json.load(response).get("choices"):
            raise ValueError("Vision smoke request returned no completion.")


def deploy(
    runtime: Runtime,
    profile: ModelServingProfile,
    cache: Path,
    model_dir: Path,
    timeout: int,
    state: Path,
) -> None:
    """Launch a model, verify its endpoint and promote the successful profile.

    Args:
        runtime: Selected runtime after a successful preflight.
        profile: Validated settings for this deployment.
        cache: Host model cache.
        model_dir: Local checkpoint snapshot.
        timeout: Readiness deadline in seconds.
        state: Repository state directory containing per-target recovery files.
    Returns:
        None after the service passes all applicable probes.
    """
    service = runtime.ensure_started(profile, cache, model_dir)
    logs = service.logs
    previous = state / runtime.name / "last-good.yaml"
    print(
        f"Waiting for {profile.model} on {service.base_url}. Logs: {logs}",
        flush=True,
    )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = runtime.status(service)
        if status == "exited":
            raise RuntimeError(f"Serving process is unavailable. Inspect logs: {logs}")
        if status == "running" and ready(profile.model, service.base_url):
            if profile.inputs == "text-image":
                verify_image_request(
                    profile.model,
                    max(1, deadline - time.monotonic()),
                    service.base_url,
                )
            settings = profile.yaml_settings()
            if previous.exists() and yaml.safe_load(previous.read_text()) != settings:
                write_atomic(previous.with_name("previous.yaml"), previous.read_bytes())
            save_yaml(previous, settings)
            print(f"Ready: {service.base_url}/v1")
            return
        time.sleep(2)
    raise RuntimeError(f"Readiness timed out after {timeout}s. Inspect logs: {logs}")
