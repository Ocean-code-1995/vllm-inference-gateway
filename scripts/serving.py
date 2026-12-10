"""Shared readiness and recovery policy for a local model deployment."""

from contextlib import ExitStack
import subprocess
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
    log_session: ExitStack | None = None,
) -> subprocess.Popen[bytes] | None:
    """Launch a model, verify its endpoint and promote the successful profile.

    Args:
        runtime: Selected runtime after a successful preflight.
        profile: Validated settings for this deployment.
        cache: Host model cache.
        model_dir: Local checkpoint snapshot.
        timeout: Readiness deadline in seconds.
        state: Repository state directory containing per-target recovery files.
        log_session: Interactive session owning the log follower through readiness and chat.
    Returns:
        The live log follower after readiness, or None for detached startup.
    """
    service = runtime.ensure_started(profile, cache, model_dir)
    follower = None
    if log_session is not None and service.follow_logs:
        follower = log_session.enter_context(
            subprocess.Popen(service.follow_logs, start_new_session=True)
        )
        log_session.callback(follower.terminate)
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
            if runtime.name == "apple" and not (state.parent / "ui/dist/index.html").is_file():
                print("To enable Model Test Chat, run make console-build, then run make start TARGET=apple again.")
            else:
                print(
                    f"Open {service.base_url}/console/ in your browser, "
                    "enter your gateway key, and click Connect to test the model."
                )
            return follower
        time.sleep(2)
    raise RuntimeError(f"Readiness timed out after {timeout}s. Inspect logs: {logs}")
