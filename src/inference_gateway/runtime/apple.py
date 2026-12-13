"""Native Metal service managed by the operator's launchd domain."""

import hashlib
import os
import plistlib
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..persistence import write_atomic
from ..profiles.models import ModelServingProfile
from ..config.launcher import LauncherSettings
from .gateway import gateway_config, guard_revision, upstream_secret
from .contract import Service, ServiceStatus, engine_config, run, write_config

METAL_VERSION = "0.34.0"


def gateway_revision(package: Path, console_available: bool) -> str:
    """Fingerprint code loaded by the Apple gateway and its console mount.

    Args:
        package: Installed inference_gateway package directory.
        console_available: Whether the built console is present at startup.
    Returns:
        Short digest used to identify the gateway launchd job configuration.
    """
    sources = [package / "api/__init__.py"]
    for folder in ("api/inference", "access", "config", "profiles"):
        sources.extend(sorted((package / folder).rglob("*.py")))
    sources.extend(package / "observability" / name for name in ("__init__.py", "events.py"))
    revision = hashlib.sha256()
    for source in sources:
        revision.update(source.relative_to(package).as_posix().encode() + b"\0")
        revision.update(hashlib.sha256(source.read_bytes()).digest())
    revision.update(bytes([console_available]))
    return revision.hexdigest()[:16]


def metal_python(executable: str | None = None) -> str:
    """Locate an interpreter with the required vLLM Metal release.

    Args:
        executable: Configured interpreter or None for automatic discovery.
    Returns:
        The absolute path of the verified interpreter.
    """
    if not executable:
        cli = shutil.which("vllm")
        if cli:
            # Console entry points normally live beside their environment's Python.
            candidate = Path(cli).resolve().with_name("python")
            if candidate.exists():
                executable = str(candidate)
    if not executable:
        local_python = Path.home() / ".venv-vllm-metal" / "bin" / "python"
        if local_python.is_file():
            executable = str(local_python)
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


def port_free(port: int) -> None:
    """Try binding the gateway’s loopback port before launching.

    Args:
        port: Local listener port.
    Returns:
        None if the bind succeeds. An occupied port raises ValueError.
    """
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as error:
            raise ValueError(
                f"Port {port} is occupied. Inspect the existing service before starting."
            ) from error


def activate_job(identifier: str, job: Path, logfile: Path, port: int) -> None:
    """Replace or reuse an owned launchd job.

    Args:
        identifier: Fully qualified launchd label.
        job: Immutable deployment plist path.
        logfile: Operator diagnostic log.
        port: Listener to check before bootstrap.
    Returns:
        None when launchd has accepted the job.
    """
    domain = identifier.rsplit("/", 1)[0]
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
        port_free(port)
        run(["launchctl", "bootstrap", domain, str(job)])
        print(f"Started {identifier}.")
    elif "state = running" not in active:
        run(["launchctl", "kickstart", identifier])
        print(f"Restarted {identifier}.")
    else:
        print(f"Reusing {identifier}.")


@dataclass
class AppleMetalRuntime:
    """Manage a repository-specific launchd job in the GUI user session."""

    root: Path
    name = "apple"
    settings: LauncherSettings
    executable: str | None = field(default=None, init=False)

    def preflight(self, cache: Path, timeout: int) -> None:
        """Check Metal prerequisites before downloading weights.

        Args:
            cache: Host cache used by the deployment.
            timeout: Maximum time for the container GPU probe, in seconds.
        Returns:
            None when the required runtime is available.
        """
        self.executable = metal_python(self.settings.vllm_metal_python)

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
        cfg["port"] = 8001
        secret = upstream_secret(self.root / ".gateway")
        directory = write_config(self.root / ".gateway/apple", cfg)
        interpreter = hashlib.sha256(os.fsencode(self.executable)).hexdigest()[:12]
        job = directory / f"private-engine-{guard_revision()}-{interpreter}.plist"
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
                        "--middleware",
                        "engine_guard.EngineGuard",
                        "--config",
                        str(directory / "serve.yaml"),
                    ],
                    "WorkingDirectory": str(self.root),
                    "RunAtLoad": True,
                    "EnvironmentVariables": {
                        "HF_HUB_OFFLINE": "1",
                        "PYTHONPATH": str(self.root / "src/inference_gateway/runtime"),
                        "VLLM_API_KEY": secret.read_text().strip(),
                        "PATH": os.environ["PATH"],
                    },
                    "StandardOutPath": str(logfile),
                    "StandardErrorPath": str(logfile),
                }
            ),
        )
        activate_job(identifier, job, logfile, 8001)
        self.start_api(profile, label, domain)
        api_log = logfile.with_name("api.log")
        return Service(
            identifier, f"tail {logfile} {api_log}",
            base_url=self.settings.base_url,
            follow_logs=("tail", "-n", "10", "-F", str(logfile), str(api_log)),
            log_file_labels={str(logfile): "model", str(api_log): "gateway"},
        )

    def start_api(
        self, profile: ModelServingProfile, engine_label: str, domain: str
    ) -> None:
        """Launch the authenticated listener with the launcher's environment.

        Args:
            profile: Validated serving settings.
            engine_label: Repository-specific engine label.
            domain: User launchd domain.
        Returns:
            None once the gateway job is registered.
        """
        state = self.root / ".gateway"
        config = gateway_config(state, self.name, profile, self.settings.policy)
        label = engine_label + ".api"
        # launchd keeps the old Python process when its plist identity is unchanged.
        revision = gateway_revision(
            Path(__file__).resolve().parents[1], (self.root / "ui/dist/index.html").is_file()
        )
        port = self.settings.gateway_port
        job = config.parent / f"service-{revision}-{port}.plist"
        logfile = state / "apple/api.log"
        write_atomic(
            job,
            plistlib.dumps(
                {
                    "Label": label,
                    "ProgramArguments": [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        "inference_gateway.api.inference.app:from_environment",
                        "--factory",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(port),
                        "--no-access-log",
                    ],
                    "WorkingDirectory": str(self.root),
                    "RunAtLoad": True,
                    "EnvironmentVariables": {
                        "GATEWAY_CONFIG": str(config),
                        "GATEWAY_KEYS": str(state / "keys"),
                        "GATEWAY_UPSTREAM_URL": "http://127.0.0.1:8001",
                        "GATEWAY_UPSTREAM_KEY_FILE": str(state / "upstream.key"),
                    },
                    "StandardOutPath": str(logfile),
                    "StandardErrorPath": str(logfile),
                }
            ),
        )
        activate_job(f"{domain}/{label}", job, logfile, port)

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
