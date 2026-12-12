"""Immutable host settings for a single launch."""

from pathlib import Path
from typing import Literal

from pydantic import Field, PositiveInt

from .gateway import GatewayPolicy, OperationalSettings


class GatewayConnection(OperationalSettings):
    """Client-visible loopback endpoint."""

    gateway_port: int = Field(default=8000, ge=1, le=65535)

    @property
    def base_url(self) -> str:
        """Return the public loopback origin.

        Returns:
            HTTP origin for readiness, console and smoke requests.
        """
        return f"http://127.0.0.1:{self.gateway_port}"


class LauncherSettings(GatewayConnection):
    """Machine-specific choices and the policy to publish after validation."""

    target: Literal["apple", "nvidia"] | None = None
    profile: str | None = None
    non_interactive: bool = False
    timeout: PositiveInt = 600
    hf_hub_cache: Path | None = None
    vllm_metal_python: str | None = None
    policy: GatewayPolicy
