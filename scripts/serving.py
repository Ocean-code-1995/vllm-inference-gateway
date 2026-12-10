"""Shared readiness and recovery policy for a local model deployment."""

import json
import time
import urllib.request
from pathlib import Path

import yaml

from inference_gateway.persistence import save_yaml, write_atomic
from inference_gateway.profiles.models import ModelServingProfile
from inference_gateway.runtime.contract import Runtime


def ready(model: str, base_url: str) -> bool:
    """Read gateway readiness for the selected deployment.

    Args:
        base_url: HTTP origin of the owned service.
        model: Model ID expected in the server’s advertised models.

    Returns:
        True when the gateway reports the expected model as ready.
    """
    try:
        with urllib.request.urlopen(f"{base_url}/readyz", timeout=5) as response:
            result = json.load(response)
            return result.get("ready") is True and result.get("model") == model
    except (OSError, ValueError, KeyError, TypeError):
        return False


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
            settings = profile.yaml_settings()
            if previous.exists() and yaml.safe_load(previous.read_text()) != settings:
                write_atomic(previous.with_name("previous.yaml"), previous.read_bytes())
            save_yaml(previous, settings)
            print(f"Ready: {service.base_url}/v1")
            return
        time.sleep(2)
    raise RuntimeError(f"Readiness timed out after {timeout}s. Inspect logs: {logs}")
