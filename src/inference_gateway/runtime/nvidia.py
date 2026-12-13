"""Containerized CUDA service managed by Docker Compose."""

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..profiles.models import ModelServingProfile, NvidiaModelServingProfile
from ..config.launcher import LauncherSettings
from .gateway import gateway_config, guard_revision, upstream_secret
from .contract import Service, ServiceStatus, engine_config, run, write_config


@dataclass
class NvidiaDockerRuntime:
    """Manage the repository's Compose inference service."""

    root: Path
    name = "nvidia"
    settings: LauncherSettings
    build_timeout: int = 600

    @property
    def compose(self) -> list[str]:
        """Build a Compose command scoped to the original project directory.

        Returns:
            Argument prefix for all Compose calls.
        """
        return ["docker", "compose", "--project-directory", str(self.root)]

    def preflight(self, cache: Path, timeout: int) -> None:
        """Check Docker and CUDA prerequisites before downloading weights.

        Args:
            cache: Host cache used by the deployment.
            timeout: Maximum time for the container GPU probe, in seconds.
        Returns:
            None when the required runtime is available.
        """
        self.build_timeout = timeout
        run(["nvidia-smi", "-L"], stdout=subprocess.DEVNULL)
        run(["docker", "compose", "version"], stdout=subprocess.DEVNULL)
        run(["docker", "info"], stdout=subprocess.DEVNULL)
        # Compose requires both bind sources even though nvidia-smi needs no model files.
        cache.mkdir(parents=True, exist_ok=True)
        env = dict(
            os.environ,
            GATEWAY_PORT=str(self.settings.gateway_port),
            COMPOSE_DISABLE_ENV_FILE="1",
            GATEWAY_DEPLOYMENT=str(self.root / ".gateway"),
            VLLM_API_KEY=upstream_secret(self.root / ".gateway").read_text().strip(),
            GATEWAY_SNAPSHOT_CACHE=str(cache),
            GATEWAY_STATE=str(self.root / ".gateway"),
        )
        subprocess.run(
            self.compose
            + [
                "run",
                *(["--pull","never"] if os.environ.get("GATEWAY_OFFLINE")=="1" else []),
                "--rm",
                "--no-deps",
                "--entrypoint",
                "nvidia-smi",
                "inference",
                "-L",
            ],
            env=env,
            check=True,
            timeout=timeout,
        )

    def ensure_started(
        self, profile: ModelServingProfile, cache: Path, model_dir: Path
    ) -> Service:
        """Start or reuse the Compose deployment.

        Args:
            profile: Validated serving settings and model alias.
            cache: Root of the shared checkpoint cache.
            model_dir: Snapshot directory on the host.
        Returns:
            Owned service handle for readiness checks and diagnostics.
        """
        cfg = engine_config(
            profile, "0.0.0.0", Path("/cache") / model_dir.relative_to(cache)
        )
        if not isinstance(profile, NvidiaModelServingProfile):
            raise ValueError("NVIDIA requires a profile with gpu-memory-utilization.")
        cfg["gpu-memory-utilization"] = profile.gpu_memory_utilization
        directory = write_config(self.root / ".gateway/nvidia", cfg)
        env = dict(
            os.environ,
            GATEWAY_PORT=str(self.settings.gateway_port),
            COMPOSE_DISABLE_ENV_FILE="1",
            GATEWAY_DEPLOYMENT=str(directory),
            GATEWAY_GUARD_REVISION=guard_revision(),
            GATEWAY_SNAPSHOT_CACHE=str(cache),
            GATEWAY_STATE=str(self.root / ".gateway"),
        )
        env["GATEWAY_CONFIG"] = str(
            gateway_config(self.root / ".gateway", self.name, profile, self.settings.policy)
        )
        env["VLLM_API_KEY"] = (
            upstream_secret(self.root / ".gateway").read_text().strip()
        )
        offline = os.environ.get("GATEWAY_OFFLINE") == "1"
        build = ["--no-build", "--pull", "never"] if offline else ["--build"]
        run(
            self.compose + ["up", "-d", *build, "gateway"],
            env=env,
            timeout=self.build_timeout,
        )
        service_id = run(
            self.compose + ["ps", "-aq", "inference"], env=env, capture_output=True
        ).stdout.strip()

        if not service_id:
            raise RuntimeError("Compose did not return an inference container ID.")
        return Service(
            service_id, f"docker logs {service_id}",
            base_url=self.settings.base_url,
            follow_logs=(*self.compose, "logs", "--no-color", "--no-log-prefix", "--tail", "10", "--follow", "gateway", "inference"),
            follow_env=env,
        )

    def status(self, service: Service) -> ServiceStatus:
        """Determine whether the container service can serve or is still starting.

        Args:
            service: Handle for this deployment.
        Returns:
            Current process lifecycle state.
        """
        result = run(
            ["docker", "inspect", "-f", "{{.State.Status}}", service.identifier],
            capture_output=True,
        )
        state = result.stdout.strip()
        if state == "running":
            return "running"
        if state in {"created", "restarting"}:
            return "starting"
        return "exited"
