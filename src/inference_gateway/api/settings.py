"""Operational settings for the single-worker gateway."""

import os
from pathlib import Path

import httpx
from pydantic import BaseModel, ConfigDict, HttpUrl, PositiveFloat, PositiveInt


class OperationalSettings(BaseModel):
    """Immutable settings with positive, finite numeric limits."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class GatewayTimeouts(OperationalSettings):
    """HTTP timeouts and deployment monitor interval, all in seconds."""

    connect: PositiveFloat = 3
    pool: PositiveFloat = 3
    write: PositiveFloat = 15
    read: PositiveFloat = 90
    receive_body: PositiveFloat = 30
    discovery: PositiveFloat = 3
    probe_interval: PositiveFloat = 5

    def upstream_timeout(self) -> httpx.Timeout:
        """Translate connection limits into the private client's timeout policy.

        Returns:
            HTTPX timeouts for each phase of a request.
        """
        return httpx.Timeout(
            connect=self.connect, pool=self.pool, write=self.write, read=self.read
        )


class AdmissionLimits(OperationalSettings):
    """Per-key quotas and maximum size of one incoming chat request."""

    requests_per_minute: PositiveInt = 60
    concurrent_chats: PositiveInt = 2
    body_bytes: PositiveInt = 8 * 1024**2


class GatewaySettings(OperationalSettings):
    """Launcher-provided connection configuration and gateway policy."""

    deployment_config: Path
    keys: Path
    upstream_url: HttpUrl
    upstream_key_file: Path
    timeouts: GatewayTimeouts = GatewayTimeouts()
    admission: AdmissionLimits = AdmissionLimits()

    @classmethod
    def from_environment(cls) -> "GatewaySettings":
        """Read the deployment paths and private engine URL from the launcher.

        Returns:
            Validated operational settings for the current process.
        """
        return cls(
            deployment_config=Path(os.environ["GATEWAY_CONFIG"]),
            keys=Path(os.environ["GATEWAY_KEYS"]),
            upstream_url=HttpUrl(os.environ["GATEWAY_UPSTREAM_URL"]),
            upstream_key_file=Path(os.environ["GATEWAY_UPSTREAM_KEY_FILE"]),
        )
