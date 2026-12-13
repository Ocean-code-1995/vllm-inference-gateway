"""Named operator authentication through one trusted OpenID Connect provider."""

import json
import os
import pwd
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

from .access_store import record_event

if TYPE_CHECKING:
    from authlib.integrations.starlette_client.apps import StarletteOAuth2App

Role = Literal["platform", "access", "auditor"]


def host_actor() -> str:
    """Identify a privileged local operation from the effective operating-system UID.

    Returns:
        Local username with a namespace distinct from federated identities.
    """
    return "host:" + pwd.getpwuid(os.geteuid()).pw_name


@dataclass(frozen=True)
class Session:
    """A short-lived server-side operator session."""

    actor: str
    role: Role
    expires: float
    csrf: str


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


def establish(
    response: Response,
    sessions: dict[str, Session],
    previous: str,
    actor: str,
    role: Role,
    lifetime: int = 1800,
) -> None:
    """Rotate the session and set a path-limited HTTPS cookie.

    Args:
        response: Browser response receiving the cookie.
        sessions: In-memory session registry.
        previous: Session to invalidate.
        actor: Authenticated identity.
        role: Authorized role.
        lifetime: Number of seconds before session expiry.
    Returns:
        None after storing server-side session state.
    """
    sessions.pop(previous, None)
    sid = secrets.token_urlsafe(32)
    sessions[sid] = Session(
        actor, role, time.monotonic() + lifetime, secrets.token_urlsafe(32)
    )
    response.set_cookie(
        "gateway_operator",
        sid,
        max_age=lifetime,
        secure=True,
        httponly=True,
        samesite="strict",
        path="/manage",
    )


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


def install_sso(
    app: FastAPI, provider: Provider, sessions: dict[str, Session], directory: Path
) -> None:
    """Register authorization code login with PKCE and no password fallback.

    Args:
        app: Restricted management listener.
        provider: Customer OIDC configuration.
        sessions: Server-side session registry.
        directory: Restricted access and audit store.
    Returns:
        None after installing the login and callback endpoints.
    """
    routes = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/manage/oidc", routes)
    callback = provider.origin + "/manage/oidc/callback"
    routes.add_middleware(
        SessionMiddleware,
        secret_key=secrets.token_urlsafe(48),
        session_cookie="gateway_flow",
        path="/manage/oidc",
        max_age=300,
        https_only=True,
        same_site="lax",
    )
    client = oidc_client(provider)
    headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}

    @routes.get("/login")
    async def login(request: Request) -> Response:
        """Start a five-minute login transaction.

        Args:
            request: Browser request initiating SSO.
        Returns:
            A redirect to the configured authorization endpoint.
        """
        request.session.clear()
        params = {"acr_values": provider.required_acr} if provider.required_acr else {}
        response = await client.authorize_redirect(request, callback, **params)
        response.headers.update(headers)
        return response

    @routes.get("/callback")
    async def complete(request: Request) -> Response:
        """Verify the code exchange and retain only the operator identity.

        Args:
            request: Browser callback with state bound to the signed flow cookie.
        Returns:
            Redirect to the console or a generic failure without provider details.
        """
        try:
            token = await client.authorize_access_token(request, leeway=10)
            claims = token["userinfo"]
            if not token.get("id_token") or not claims.get("nonce"):
                raise ValueError("ID token required.")
            actor, role = provider.identify(claims)
            lifetime = min(1800, int(claims["exp"] - time.time()))
            if lifetime <= 0:
                raise ValueError("Expired identity.")
        except Exception:
            return Response(
                "Operator sign-in failed. Check provider access and retry.",
                status_code=403,
                headers=headers,
            )
        finally:
            request.session.clear()
        await run_in_threadpool(
            record_event, directory, actor, "login", role, "success"
        )
        response = RedirectResponse(
            "/console/api-keys", status_code=303, headers=headers
        )
        establish(
            response,
            sessions,
            request.cookies.get("gateway_operator", ""),
            actor,
            role,
            lifetime,
        )
        return response
