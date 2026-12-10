"""Shared contract and configuration for owned inference services."""

import hashlib
import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol, TypedDict

from ..persistence import save_yaml
from ..profiles.models import ModelServingProfile

ServiceStatus = Literal["starting", "running", "exited"]


@dataclass(frozen=True)
class Service:
    """The runtime-owned process identity, HTTP origin, and log command."""

    identifier: str
    logs: str
    base_url: str = "http://127.0.0.1:8000"
    follow_logs: tuple[str, ...] = ()
    follow_env: dict[str, str] | None = field(default=None, repr=False, compare=False)
    log_file_labels: dict[str, str] = field(default_factory=dict)


class Runtime(Protocol):
    """The local service lifecycle used by the launcher."""

    name: str

    def preflight(self, cache: Path, timeout: int) -> None:
        """Check runtime prerequisites before fetching weights.

        Args:
            cache: Host model cache to use for this deployment.
            timeout: Maximum GPU probe duration in seconds.
        Returns:
            None once the prerequisites have been verified.
        """
        ...

    def ensure_started(
        self, profile: ModelServingProfile, cache: Path, model_dir: Path
    ) -> Service:
        """Start or reuse this runtime's configured model service.

        Args:
            profile: Validated model settings.
            cache: Host model cache.
            model_dir: Local snapshot of the pinned checkpoint.
        Returns:
            Handle to the owned service, which may still be starting.
        """
        ...

    def status(self, service: Service) -> ServiceStatus:
        """Inspect the owned service during startup.

        Args:
            service: Handle returned by ensure_started.
        Returns:
            Starting, running, or exited independently of HTTP readiness.
        """
        ...


def run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
    """Run a checked text-mode subprocess with a default 30-second timeout.

    Args:
        argv: Executable and arguments in invocation order.
        **kwargs: Additional subprocess options such as env and capture_output.

    Returns:
        The completed process with text output when captured.
    """
    kwargs.setdefault("timeout", 30)
    return subprocess.run(argv, check=True, text=True, **kwargs)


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
    profile: ModelServingProfile, host: str, model_path: str | Path
) -> EngineConfig:
    """Translate launcher settings into a vLLM serving configuration.

    Args:
        profile: Validated model serving settings.
        host: Listen address inside the serving environment.
        model_path: Checkpoint directory as seen by the serving process.

    Returns:
        Engine options including the model alias and per-modality limits.
    """
    limits = {
        "image": profile.images_per_request
        if profile.inputs == "text-image"
        and isinstance(profile.images_per_request, int)
        else 0,
        "video": 0,
        "audio": 0,
    }
    cfg: EngineConfig = {
        "model": str(model_path),
        "served-model-name": [profile.served_model_name],
        "host": host,
        "port": 8000,
        "max-model-len": profile.max_model_len,
        "limit-mm-per-prompt": limits,
    }
    if profile.inputs == "text":
        cfg["language-model-only"] = True
    return cfg


def write_config(state: Path, cfg: EngineConfig) -> Path:
    """Persist the configuration under its existing content-derived directory.

    Args:
        state: Target-specific state directory.
        cfg: Engine settings as seen by the serving process.
    Returns:
        Deployment directory containing serve.yaml.
    """
    digest = hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()
    directory = state / digest
    save_yaml(directory / "serve.yaml", cfg)
    return directory
