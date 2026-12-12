"""Select a local inference runtime for the operator's host."""

import platform
from pathlib import Path

from ..config.launcher import LauncherSettings
from .apple import AppleMetalRuntime
from .contract import Runtime
from .nvidia import NvidiaDockerRuntime


def select_runtime(
    settings: LauncherSettings, root: Path
) -> Runtime:
    """Resolve a target compatible with the local operating system.

    Args:
        root: Repository root that owns the service.
        settings: Validated launcher settings for this deployment.

    Returns:
        Lifecycle implementation for this machine.
    """
    system = platform.system()
    target = settings.target or (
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
        if settings.gateway_port == 8001:
            raise ValueError("GATEWAY_PORT 8001 is reserved for the Apple engine.")
        return AppleMetalRuntime(root, settings=settings)
    if system != "Linux":
        raise ValueError(
            "The NVIDIA target requires a local Linux host with CUDA and Docker."
        )
    return NvidiaDockerRuntime(root, settings=settings)
