"""Resolve host configuration before any model lookup or process launch."""

import os
from pathlib import Path

from dotenv import dotenv_values
from pydantic import ValidationError

from .launcher import GatewayConnection, LauncherSettings
from .yaml_loader import read_mapping

HOST_FIELDS = {
    "TARGET": "target",
    "PROFILE": "profile",
    "NON_INTERACTIVE": "non_interactive",
    "STARTUP_TIMEOUT": "timeout",
    "HF_HUB_CACHE": "hf_hub_cache",
    "VLLM_METAL_PYTHON": "vllm_metal_python",
    "GATEWAY_PORT": "gateway_port",
}


def load_connection(root: Path) -> GatewayConnection:
    """Resolve the client endpoint independently of deployment settings.

    Args:
        root: Repository root containing the optional local environment file.
    Returns:
        Validated loopback connection for the running gateway.
    """
    port = os.getenv("GATEWAY_PORT") or dotenv_values(
        root / ".env", interpolate=False
    ).get("GATEWAY_PORT")
    return GatewayConnection.model_validate({"gateway_port": port} if port else {})


def load_settings(root: Path, **options: str | bool | int | None) -> LauncherSettings:
    """Resolve explicit flags, environment, local file and shared policy in order.

    Args:
        root: Repository root, independent of the caller's working directory.
        **options: Explicit launcher arguments. None leaves lower sources in effect.
    Returns:
        Validated settings or a safe field-specific error before deployment.
    """
    path = root / "config/gateway.yaml"
    policy = read_mapping(path)
    values: dict[str, object] = {"policy": policy}
    local = dotenv_values(root / ".env", interpolate=False)
    for source in (local, os.environ):
        for key, value in source.items():
            if key in HOST_FIELDS:
                # Make exports unset command variables as empty strings.
                if value:
                    values[HOST_FIELDS[key]] = value
            elif key.startswith(("GATEWAY_TIMEOUTS__", "GATEWAY_ADMISSION__")):
                group, field = key.removeprefix("GATEWAY_").lower().split("__", 1)
                section = policy.setdefault(group, {})
                if not isinstance(section, dict):
                    raise ValueError(f"{path}: expected a mapping for {group}.")
                section[field] = value
    for field in ("hf_hub_cache", "vllm_metal_python"):
        configured = values.get(field)
        if isinstance(configured, str):
            values[field] = str(root / Path(configured).expanduser())
    values.update({key: value for key, value in options.items() if value is not None})
    try:
        return LauncherSettings.model_validate(values)
    except ValidationError as exc:
        issues = []
        for error in exc.errors(include_input=False, include_context=False):
            parts = [str(part) for part in error["loc"]]
            if parts[0] == "policy":
                name = "GATEWAY_" + "__".join(parts[1:]).upper()
            else:
                name = "STARTUP_TIMEOUT" if parts[0] == "timeout" else parts[0].upper()
            issues.append(f"{name}: {error['msg']}")
        raise ValueError("Invalid configuration: " + ", ".join(issues)) from None
