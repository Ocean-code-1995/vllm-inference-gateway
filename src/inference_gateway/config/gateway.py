"""Operational settings for the single-worker gateway."""

from pathlib import Path

import httpx
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    PositiveFloat,
    PositiveInt,
    field_validator,
)


class OperationalSettings(BaseModel):
    """Immutable settings with positive, finite numeric limits."""

    model_config = ConfigDict(
        frozen=True, extra="forbid", allow_inf_nan=False, hide_input_in_errors=True
    )


class NumericPolicy(OperationalSettings):
    """Numeric policy fields accept string overrides and reject YAML booleans."""

    @field_validator("*", mode="before")
    @classmethod
    def reject_boolean(cls, value: object) -> object:
        """Reject YAML booleans before numeric coercion.

        Args:
            value: Raw timeout or quota.
        Returns:
            Unmodified input for numeric validation.
        """
        if isinstance(value, bool):
            raise ValueError("Expected a numeric value.")
        return value


class GatewayTimeouts(NumericPolicy):
    """HTTP timeouts and deployment monitor interval, all in seconds."""

    connect: PositiveFloat
    pool: PositiveFloat
    write: PositiveFloat
    read: PositiveFloat
    receive_body: PositiveFloat
    discovery: PositiveFloat
    probe_interval: PositiveFloat

    def upstream_timeout(self) -> httpx.Timeout:
        """Translate connection limits into the private client's timeout policy.

        Returns:
            HTTPX timeouts for each phase of a request.
        """
        return httpx.Timeout(
            connect=self.connect, pool=self.pool, write=self.write, read=self.read
        )


class AdmissionLimits(NumericPolicy):
    """Per-key quotas and maximum size of one incoming chat request."""

    requests_per_minute: PositiveInt
    concurrent_chats: PositiveInt
    body_bytes: PositiveInt
    max_active_generations: PositiveInt
    max_active_token_counts: PositiveInt
    default_output_tokens: PositiveInt
    max_output_tokens: PositiveInt


class GatewayPolicy(OperationalSettings):
    """Complete effective policy for a newly generated snapshot."""

    timeouts: GatewayTimeouts
    admission: AdmissionLimits


# Snapshots created before policy serialization used these fixed values.
# Keep their behavior independent of subsequent operator edits to gateway.yaml.
LEGACY_POLICY = GatewayPolicy(
    timeouts=GatewayTimeouts(
        connect=3,
        pool=3,
        write=15,
        read=90,
        receive_body=30,
        discovery=3,
        probe_interval=5,
    ),
    admission=AdmissionLimits(
        requests_per_minute=60,
        concurrent_chats=2,
        body_bytes=8 * 1024**2,
        max_active_generations=4,
        max_active_token_counts=2,
        default_output_tokens=512,
        max_output_tokens=2048,
    ),
)


class GatewaySettings(BaseSettings):
    """Private connection details supplied by launchd or Compose."""

    model_config = SettingsConfigDict(
        env_prefix="GATEWAY_",
        env_ignore_empty=True,
        frozen=True,
        hide_input_in_errors=True,
    )

    deployment_config: Path = Field(validation_alias="GATEWAY_CONFIG")
    keys: Path
    upstream_url: HttpUrl
    upstream_key_file: Path
