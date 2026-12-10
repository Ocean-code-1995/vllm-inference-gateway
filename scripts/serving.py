"""Hardware checks, runtime ownership and bounded service startup."""

import base64
import hashlib
import json
import os
import platform
import plistlib
import shutil
import socket
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Any, TypedDict

import yaml

from profiles import Profile, save_yaml, write_atomic

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".gateway"
METAL_VERSION = "0.34.0"
LABEL = "local.vllm.gateway." + hashlib.sha256(os.fsencode(ROOT)).hexdigest()[:12]
DOMAIN = f"gui/{os.getuid()}"
COMPOSE = ["docker", "compose", "--project-directory", str(ROOT)]


def run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
    """Run a checked text-mode subprocess with a 30-second timeout.

    Args:
        argv: Executable and arguments in invocation order.
        **kwargs: Additional subprocess options such as env and capture_output.

    Returns:
        The completed process with text output when captured.
    """
    return subprocess.run(argv, check=True, timeout=30, text=True, **kwargs)


def detect(explicit: str | None) -> str:
    """Resolve a target compatible with the local operating system.

    Args:
        explicit: Requested runtime, or None for host-based selection.

    Returns:
        The selected target name, apple or nvidia.
    """
    if explicit and explicit not in {"apple", "nvidia"}:
        raise ValueError(f"Unknown target {explicit!r}. Choose apple or nvidia.")
    system = platform.system()
    target = explicit or (
        "apple" if system == "Darwin" and platform.machine() == "arm64" else "nvidia"
    )
    if target == "apple":
        if (
            system != "Darwin"
            or platform.machine() != "arm64"
            or int(platform.mac_ver()[0].split(".")[0]) < 15
        ):
            raise ValueError(
                "Apple requires an Apple Silicon Mac with macOS 15 or newer."
            )
    elif system != "Linux":
        raise ValueError(
            "The NVIDIA target requires a local Linux host with CUDA and Docker."
        )
    return target


def metal_python() -> str:
    """Locate an interpreter with the required vLLM Metal release.

    Returns:
        The absolute path of the verified interpreter.
    """
    executable = os.getenv("VLLM_METAL_PYTHON")
    if not executable:
        cli = shutil.which("vllm")
        if cli:
            # Console entry points normally live beside their environment's Python.
            candidate = Path(cli).resolve().with_name("python")
            if candidate.exists():
                executable = str(candidate)
    if not executable:
        raise ValueError(
            "Install vllm-metal 0.34.0 and set VLLM_METAL_PYTHON to its Python executable."
        )
    command = [
        executable,
        "-c",
        "from importlib.metadata import version;print(version('vllm-metal'))",
    ]
    if run(command, capture_output=True).stdout.strip() != METAL_VERSION:
        raise ValueError(
            f"Set VLLM_METAL_PYTHON to an environment with vllm-metal {METAL_VERSION}."
        )
    return str(Path(executable).absolute())


def check_runtime(target: str) -> str | None:
    """Verify the prerequisites for the selected runtime.

    Args:
        target: Selected local runtime, either apple or nvidia.

    Returns:
        The verified Metal interpreter path on Apple or None on NVIDIA.
    """
    if target == "apple":
        return metal_python()
    run(["nvidia-smi", "-L"], stdout=subprocess.DEVNULL)
    run(["docker", "compose", "version"], stdout=subprocess.DEVNULL)
    run(["docker", "info"], stdout=subprocess.DEVNULL)
    return None


def probe_cuda(cache: Path, timeout: int) -> None:
    """Run nvidia-smi inside the configured inference container.

    Args:
        cache: Directory containing the Hugging Face Hub cache.
        timeout: Maximum probe duration in seconds.

    Returns:
        None when the container probe succeeds.
    """
    # Compose requires both bind sources even though nvidia-smi needs no model files.
    cache.mkdir(parents=True, exist_ok=True)
    env = dict(
        os.environ, GATEWAY_DEPLOYMENT=str(STATE), GATEWAY_SNAPSHOT_CACHE=str(cache)
    )
    subprocess.run(
        COMPOSE
        + ["run", "--rm", "--no-deps", "--entrypoint", "nvidia-smi", "inference", "-L"],
        env=env,
        check=True,
        timeout=timeout,
    )


EngineConfig = TypedDict(
    "EngineConfig",
    {
        "model": str,
        "served-model-name": list[str],
        "host": str,
        "port": int,
        "max-model-len": int,
        "limit-mm-per-prompt": dict[str, int],
        "language-model-only": bool,
        "gpu-memory-utilization": float,
    },
    total=False,
)


def engine_config(
    profile: Profile, target: str, model_path: str | Path
) -> EngineConfig:
    """Translate launcher settings into a vLLM serving configuration.

    Args:
        profile: Validated or editable gateway settings keyed by their YAML names.
        target: Selected local runtime, either apple or nvidia.
        model_path: Checkpoint directory as seen by the serving process.

    Returns:
        Engine options including the model alias and per-modality limits.
    """
    limits = {
        "image": profile.get("images-per-request", 1)
        if profile["inputs"] == "text-image"
        else 0,
        "video": 0,
        "audio": 0,
    }
    cfg: EngineConfig = {
        "model": str(model_path),
        "served-model-name": [profile["model"]],
        "host": "0.0.0.0" if target == "nvidia" else "127.0.0.1",
        "port": 8000,
        "max-model-len": profile["max-model-len"],
        "limit-mm-per-prompt": limits,
    }
    if profile["inputs"] == "text":
        cfg["language-model-only"] = True
    if target == "nvidia":
        cfg["gpu-memory-utilization"] = profile["gpu-memory-utilization"]
    return cfg


def apple_loaded() -> str:
    """Inspect the gateway’s job in the user launchd domain.

    Returns:
        The launchctl status text or an empty string when lookup fails.
    """
    result = subprocess.run(
        ["launchctl", "print", f"{DOMAIN}/{LABEL}"],
        check=False,
        capture_output=True,
        timeout=5,
    )
    return result.stdout.decode() if result.returncode == 0 else ""


def port_free() -> None:
    """Try binding the gateway’s loopback port before launching.

    Returns:
        None if the bind succeeds. An occupied port raises ValueError.
    """
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", 8000))
        except OSError as error:
            raise ValueError(
                "Port 8000 is occupied. Inspect the existing service before starting."
            ) from error


def ready(model: str) -> bool:
    """Probe local health and model discovery.

    Args:
        model: Model ID expected in the server’s advertised models.

    Returns:
        True when both probes succeed and the expected model is listed.
    """
    try:
        with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=2):
            pass
        with urllib.request.urlopen(
            "http://127.0.0.1:8000/v1/models", timeout=2
        ) as response:
            return any(item["id"] == model for item in json.load(response)["data"])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def verify_image_request(model: str, timeout: float) -> None:
    """Submit an inline PNG through the local chat endpoint.

    Args:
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
        "http://127.0.0.1:8000/v1/chat/completions",
        json.dumps(payload).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if not json.load(response).get("choices"):
            raise ValueError("Vision smoke request returned no completion.")


def deploy(
    target: str,
    profile: Profile,
    cache: Path,
    model_dir: Path,
    executable: str | None,
    timeout: int,
) -> None:
    """Launch the selected runtime and record the profile once ready.

    Args:
        target: Selected local runtime, either apple or nvidia.
        profile: Validated or editable gateway settings keyed by their YAML names.
        cache: Directory containing the Hugging Face Hub cache.
        model_dir: Local directory containing the pinned snapshot.
        executable: Metal interpreter path for Apple or None for NVIDIA.
        timeout: Readiness deadline in seconds after launching the service.

    Returns:
        None after readiness and any requested image probe succeed.
    """
    path = (
        Path("/cache") / model_dir.relative_to(cache)
        if target == "nvidia"
        else model_dir
    )
    cfg = engine_config(profile, target, path)
    digest = hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()
    directory = STATE / target / digest
    save_yaml(directory / "serve.yaml", cfg)
    env = dict(
        os.environ, GATEWAY_DEPLOYMENT=str(directory), GATEWAY_SNAPSHOT_CACHE=str(cache)
    )
    previous = STATE / target / "last-good.yaml"
    if target == "nvidia":
        run(COMPOSE + ["up", "-d", "inference"], env=env)
        service_id = run(
            COMPOSE + ["ps", "-aq", "inference"], env=env, capture_output=True
        ).stdout.strip()

        def alive() -> bool:
            """Check whether the selected service can still reach readiness.

            Returns:
                True if Docker reports that the inference container is running.
            """
            state = run(
                ["docker", "inspect", "-f", "{{.State.Status}}", service_id],
                capture_output=True,
            )
            return state.stdout.strip() == "running"

        logs = f"docker logs {service_id}"
    else:
        job = directory / "service.plist"
        logfile = STATE / "apple" / "serve.log"
        write_atomic(
            job,
            plistlib.dumps(
                {
                    "Label": LABEL,
                    "ProgramArguments": [
                        executable,
                        "-m",
                        "vllm.entrypoints.cli.main",
                        "serve",
                        "--config",
                        str(directory / "serve.yaml"),
                    ],
                    "WorkingDirectory": str(ROOT),
                    "RunAtLoad": True,
                    "EnvironmentVariables": {
                        "HF_HUB_OFFLINE": "1",
                        "PATH": os.environ["PATH"],
                    },
                    "StandardOutPath": str(logfile),
                    "StandardErrorPath": str(logfile),
                }
            ),
        )
        active = apple_loaded()
        if active and f"path = {job}\n" not in active:
            run(["launchctl", "bootout", f"{DOMAIN}/{LABEL}"])
            active = ""
        if not active:
            port_free()
            run(["launchctl", "bootstrap", DOMAIN, str(job)])
        elif "state = running" not in active:
            run(["launchctl", "kickstart", f"{DOMAIN}/{LABEL}"])

        def alive() -> bool:
            """Check whether the selected service can still reach readiness.

            Returns:
                True while the service is running or its first launchd spawn is pending.
            """
            status = apple_loaded()
            # bootstrap returns while launchd is preparing the first spawn.
            return (
                "state = running" in status
                or "last exit code = (never exited)" in status
            )

        logs = f"tail {logfile}"
    print(f"Waiting for {profile['model']} on 127.0.0.1:8000. Logs: {logs}", flush=True)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not alive():
            raise RuntimeError(f"Serving process is unavailable. Inspect logs: {logs}")
        if ready(profile["model"]):
            if profile["inputs"] == "text-image":
                verify_image_request(
                    profile["model"], max(1, deadline - time.monotonic())
                )
            if previous.exists() and yaml.safe_load(previous.read_text()) != profile:
                write_atomic(previous.with_name("previous.yaml"), previous.read_bytes())
            save_yaml(previous, profile)
            print("Ready: http://127.0.0.1:8000/v1")
            return
        time.sleep(2)
    raise RuntimeError(f"Readiness timed out after {timeout}s. Inspect logs: {logs}")
