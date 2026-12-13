"""Shared readiness and recovery policy for a local model deployment."""

from contextlib import ExitStack
import os
import sys
import threading
import subprocess
from typing import BinaryIO
import json
import time
import urllib.request
from pathlib import Path


from inference_gateway.config.yaml_loader import read_mapping
from inference_gateway.observability.terminal import render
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


def display_logs(pipe: BinaryIO, color: bool, log_file_labels: dict[str, str]) -> None:
    """Print formatted gateway events and native diagnostics as they arrive.

    Args:
        pipe: Combined output stream from the log follower.
        color: Whether the destination supports colored output.
        log_file_labels: Files followed by tail and their operator-facing names.
    Returns:
        None when the follower closes its output.
    """
    headers = {f"==> {path} <==": label for path, label in log_file_labels.items()}
    source = None
    for raw in pipe:
        line = raw.decode(errors="replace").rstrip("\r\n")
        if line in headers:
            source = headers[line]
            continue
        rendered = render(line, color)
        print(f"[{source}] {rendered}" if source and rendered else rendered, flush=True)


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
    start_time = time.perf_counter()
    service = runtime.ensure_started(profile, cache, model_dir)
    follower = None
    if log_session is not None and service.follow_logs:
        follower = log_session.enter_context(
            subprocess.Popen(
                service.follow_logs,
                start_new_session=True,
                env=service.follow_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
        )
        assert follower.stdout is not None
        color = (
            sys.stdout.isatty()
            and "NO_COLOR" not in os.environ
            and os.getenv("TERM") != "dumb"
        )
        reader = threading.Thread(
            target=display_logs, args=(follower.stdout, color, service.log_file_labels)
        )
        reader.start()
        log_session.callback(reader.join)
        log_session.callback(follower.terminate)
    logs = service.logs
    previous = state / runtime.name / "last-good.yaml"
    log_hint = "" if follower is not None else f" Logs: {logs}"
    print(
        f"Waiting for {profile.served_model_name} on {service.base_url}.{log_hint}",
        flush=True,
    )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = runtime.status(service)
        if status == "exited":
            raise RuntimeError(f"Serving process is unavailable. Inspect logs: {logs}")
        if status == "running" and ready(profile.served_model_name, service.base_url):
            settings = profile.yaml_settings()
            if previous.exists() and read_mapping(previous) != settings:
                write_atomic(previous.with_name("previous.yaml"), previous.read_bytes())
            save_yaml(previous, settings)
            write_atomic(
                state / "last-deployment.json",
                json.dumps(
                    {
                        "target": runtime.name,
                        "model": profile.served_model_name,
                        "checkpoint": profile.model,
                        "revision": profile.revision,
                        "context": profile.max_model_len,
                        "inputs": profile.inputs,
                        "at": int(time.time()),
                    }
                ).encode(),
            )
            print(
                f"Ready: {service.base_url}/v1 ({time.perf_counter() - start_time:.1f} s)"
            )
            if (
                runtime.name == "apple"
                and not (state.parent / "ui/dist/index.html").is_file()
            ):
                print(
                    "To enable Model Test Chat, run make console-build, then run make start TARGET=apple again."
                )
            else:
                print(
                    f"Open {service.base_url}/console/ in your browser, "
                    "enter your API key, and click Connect to test the model."
                )
            return follower
        time.sleep(2)
    raise RuntimeError(f"Readiness timed out after {timeout}s. Inspect logs: {logs}")
