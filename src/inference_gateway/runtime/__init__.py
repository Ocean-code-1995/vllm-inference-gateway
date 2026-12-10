"""Select a local inference runtime for the operator's host."""

import platform
from pathlib import Path

from .apple import AppleMetalRuntime
from .contract import Runtime
from .nvidia import NvidiaDockerRuntime


def select_runtime(explicit: str | None, root: Path) -> Runtime:
    """Resolve a target compatible with the local operating system.

    Args:
        explicit: Requested runtime, or None for host-based selection.
        root: Repository root that owns the service.

    Returns:
        Lifecycle implementation for this machine.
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
        return AppleMetalRuntime(root)
    if system != "Linux":
        raise ValueError(
            "The NVIDIA target requires a local Linux host with CUDA and Docker."
        )
    return NvidiaDockerRuntime(root)
