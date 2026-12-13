"""Named operator authentication through one trusted OpenID Connect provider."""

import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

if TYPE_CHECKING:
    from authlib.integrations.starlette_client.apps import StarletteOAuth2App

Role = Literal["platform", "access", "auditor"]


class Provider(BaseModel):
    """Explicit trusted endpoints and customer group mappings for one tenant."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    origin: str
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    client_id: str = Field(min_length=1)
    client_secret: SecretStr = Field(min_length=1)
    groups: dict[str, Role] = Field(min_length=1)
    scope: str = "openid"
    required_acr: str | None = None

    @field_validator(
        "origin", "issuer", "authorization_endpoint", "token_endpoint", "jwks_uri"
    )
    @classmethod
    def validate_url(cls, value: str) -> str:
        """Reject ambiguous or cleartext provider endpoints.

        Args:
            value: Operator-configured absolute HTTPS URL.
        Returns:
            Validated URL retaining the issuer's exact spelling.
        """
        parts = urlsplit(value)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or "*" in parts.hostname
            or any(ch.isspace() for ch in value)
            or parts.username is not None
            or parts.fragment
            or parts.query
        ):
            raise ValueError("Expected an absolute HTTPS endpoint.")
        return value

    def identify(self, claims: dict[str, object]) -> tuple[str, Role]:
        """Map verified claims to one operator role without trusting browser headers.

        Args:
            claims: Signature, audience, issuer, nonce and time verified ID claims.
        Returns:
            Stable issuer and subject identity and a single unambiguous role.
        """
        groups = claims.get("groups")
        sub = claims.get("sub")
        if (
            claims.get("iss") != self.issuer
            or not isinstance(sub, str)
            or not sub
            or not sub.isprintable()
            or not isinstance(groups, list)
            or not all(isinstance(g, str) for g in groups)
            or (self.required_acr and self.required_acr != claims.get("acr"))
        ):
            raise ValueError("Missing operator identity or assurance.")
        roles = {self.groups[g] for g in groups if g in self.groups}
        if len(roles) != 1:
            raise ValueError("Expected one operator role.")
        return self.issuer + "#" + sub, roles.pop()


def configured_provider() -> Provider | None:
    """Read an explicit secret-mounted JSON configuration.

    Returns:
        Validated provider or None only when the setting is absent.
    """
    path = os.environ.get("GATEWAY_OIDC_FILE")
    if path is None:
        return None
    provider = Provider.model_validate(json.loads(Path(path).read_text()))
    if urlsplit(provider.origin).path or "openid" not in provider.scope.split():
        raise ValueError("Use a bare HTTPS origin and include openid.")
    return provider


def oidc_client(provider: Provider) -> "StarletteOAuth2App":
    """Create an independent OIDC client for one login flow.

    Args:
        provider: Site authentication configuration.
    Returns:
        PKCE client pinned to the trusted issuer and signature algorithm.
    """
    from authlib.integrations.starlette_client import OAuth

    return OAuth().register(
        "customer",
        client_id=provider.client_id,
        client_secret=provider.client_secret.get_secret_value(),
        authorize_url=provider.authorization_endpoint,
        access_token_url=provider.token_endpoint,
        jwks_uri=provider.jwks_uri,
        issuer=provider.issuer,
        id_token_signing_alg_values_supported=["RS256"],
        client_kwargs={
            "scope": provider.scope,
            "code_challenge_method": "S256",
            "timeout": 8,
        },
    )
