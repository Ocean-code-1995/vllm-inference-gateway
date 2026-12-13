"""Recipient-only HTML, federated login and explicit one-time claims."""

import os
import re
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware
from starlette.staticfiles import StaticFiles

from inference_gateway.config.loader import load_connection
from inference_gateway.identity.provider import Provider

from .routes import register_routes


def public_endpoint(root: Path, managed: bool) -> str | None:
    """Resolve the consumer address without trusting request headers.

    Args:
        root: Repository root for local settings.
        managed: Forbid advertising localhost to remote clients.
    Returns:
        Configured HTTPS API base or local development endpoint.
    """
    value = os.getenv("GATEWAY_PUBLIC_BASE_URL")
    if value:
        Provider.validate_url(value)
        if not re.fullmatch(
            r"https://[A-Za-z0-9._:-]+(?:/[A-Za-z0-9._~-]+)*/v1", value
        ):
            raise ValueError("GATEWAY_PUBLIC_BASE_URL must end in /v1.")
        return value
    if managed:
        return None
    try:
        return load_connection(root).base_url + "/v1"
    except (ValueError, OSError):
        return None


def collection_origin(provider: Provider | None, origin: str) -> str:
    """Resolve the collection host for generated links.

    Args:
        provider: Required for any remote collection host.
        origin: Configured administration origin.
    Returns:
        Explicit bare HTTPS origin or the console's own origin.
    """
    value = os.getenv("GATEWAY_COLLECTION_ORIGIN", origin)
    Provider.validate_url(value)
    if (
        urlsplit(value).path
        or "\\" in value
        or (
            value != origin
            and (not provider or urlsplit(value).hostname == urlsplit(origin).hostname)
        )
    ):
        raise ValueError("Use a separate HTTPS collection hostname with SSO.")
    return value


def recipient_app(
    root: Path, origin: str, provider: Provider | None, endpoint: str | None
) -> FastAPI:
    """Build collection-only routes, independent of operator cookies and roles.

    Args:
        root: Installation with UI assets and access store.
        origin: Trusted collection origin.
        provider: Required identity authority outside local mode.
        endpoint: Approved consumer-facing URL.
    Returns:
        Application mounted under /collect.
    """
    app = FastAPI(
        docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False
    )
    ui = root / "ui/dist"
    app.mount("/assets", StaticFiles(directory=ui / "assets"))
    if provider:
        app.add_middleware(
            SessionMiddleware,
            secret_key=secrets.token_urlsafe(48),
            session_cookie="gateway_collection",
            path="/collect",
            max_age=300,
            https_only=True,
            same_site="lax",
        )

    register_routes(app, root, origin, provider, endpoint)
    return app
