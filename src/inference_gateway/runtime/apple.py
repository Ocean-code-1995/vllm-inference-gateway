"""Native Metal service managed by the operator's launchd domain."""

import hashlib
import os
import plistlib
import shutil
import socket
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..persistence import write_atomic
from ..profiles.models import ModelServingProfile
from .contract import Service, ServiceStatus, engine_config, run, write_config

METAL_VERSION = "0.34.0"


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


def apple_loaded(identifier: str) -> str:
    """Inspect the gateway’s job in the user launchd domain.

    Args:
        identifier: Fully qualified launchd job name.

    Returns:
        The launchctl status text or an empty string when lookup fails.
    """
    result = subprocess.run(
        ["launchctl", "print", identifier],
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


@dataclass
class AppleMetalRuntime:
    """Manage a repository-specific launchd job in the GUI user session."""

    root: Path
    name = "apple"
    executable: str | None = field(default=None, init=False)

    def preflight(self, cache: Path, timeout: int) -> None:
        """Check Metal prerequisites before downloading weights.

        Args:
            cache: Host cache used by the deployment.
            timeout: Maximum time for the container GPU probe, in seconds.
        Returns:
            None when the required runtime is available.
        """
        self.executable = metal_python()

    def ensure_started(
        self, profile: ModelServingProfile, cache: Path, model_dir: Path
    ) -> Service:
        """Start or reuse the launchd deployment.

        Args:
            profile: Validated serving settings and model alias.
            cache: Root of the shared checkpoint cache.
            model_dir: Snapshot directory on the host.
        Returns:
            Owned service handle for readiness checks and diagnostics.
        """
        if self.executable is None:
            raise RuntimeError("Run Metal preflight before starting inference.")
        label = (
            "local.vllm.gateway."
            + hashlib.sha256(os.fsencode(self.root)).hexdigest()[:12]
        )
        domain = f"gui/{os.getuid()}"
        identifier = f"{domain}/{label}"
        cfg = engine_config(profile, "127.0.0.1", model_dir)
        directory = write_config(self.root / ".gateway/apple", cfg)
        job = directory / "service.plist"
        logfile = self.root / ".gateway/apple" / "serve.log"
        write_atomic(
            job,
            plistlib.dumps(
                {
                    "Label": label,
                    "ProgramArguments": [
                        self.executable,
                        "-m",
                        "vllm.entrypoints.cli.main",
                        "serve",
                        "--config",
                        str(directory / "serve.yaml"),
                    ],
                    "WorkingDirectory": str(self.root),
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
        active = apple_loaded(identifier)
        unloading = "state = SIGTERMed" in active
        if active and not unloading and f"path = {job}\n" not in active:
            run(["launchctl", "bootout", identifier])
            unloading = True
        if unloading:
            # bootout can return before launchd releases the label and port.
            deadline = time.monotonic() + 30
            while apple_loaded(identifier):
                if time.monotonic() >= deadline:
                    raise RuntimeError(
                        f"Timed out unloading {identifier}. Inspect logs: tail {logfile}"
                    )
                time.sleep(0.1)
            active = ""
        if not active:
            port_free()
            run(["launchctl", "bootstrap", domain, str(job)])
        elif "state = running" not in active:
            run(["launchctl", "kickstart", identifier])

        return Service(identifier, f"tail {logfile}")

    def status(self, service: Service) -> ServiceStatus:
        """Determine whether the launchd service can serve or is still starting.

        Args:
            service: Handle for this deployment.
        Returns:
            Current process lifecycle state.
        """
        details = apple_loaded(service.identifier)
        if "state = running" in details:
            return "running"
        if "last exit code = (never exited)" in details:
            return "starting"
        return "exited"
