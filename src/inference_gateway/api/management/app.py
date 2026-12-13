"""Loopback-only HTTPS operator console with an independent lifecycle."""

import errno
import secrets
import socket
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.routing import Host
from starlette.staticfiles import StaticFiles

from inference_gateway.api.collection.app import (
    collection_origin,
    public_endpoint,
    recipient_app,
)
from inference_gateway.config.loader import load_connection
from inference_gateway.identity.provider import (
    Provider,
    configured_provider,
)
from inference_gateway.identity.sessions import Session

from .auth import install_sso
from .operator import operator_app
from .relay import chat_routes


def console(
    root: Path, port: int, password: str, *, provider: Provider | None = None
) -> FastAPI:
    """Build the management listener without loading any model or engine secrets.

    Args:
        root: Repository root.
        port: Local HTTPS port.
        password: Random per-launch local credential.
        provider: Exclusive enterprise login configuration when enabled.
    Returns:
        Isolated management application.
    """
    app = FastAPI(
        docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False
    )

    directory = root / ".gateway" / "keys"
    ui = root / "ui" / "dist"
    origin = provider.origin if provider else f"https://127.0.0.1:{port}"
    sessions: dict[str, Session] = {}
    recipient_origin = collection_origin(provider, origin)
    endpoint = public_endpoint(root, bool(provider))
    recipient = recipient_app(root, recipient_origin, provider, endpoint)
    if recipient_origin == origin:
        app.mount("/collect", recipient)
    else:
        isolated = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        isolated.mount("/collect", recipient)
        app.router.routes.append(
            Host(urlsplit(recipient_origin).hostname or "", app=isolated)
        )
    if provider:
        install_sso(app, provider, sessions, directory)
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=[urlsplit(origin).hostname, urlsplit(recipient_origin).hostname],
        www_redirect=False,
    )
    mode = "sso" if provider else "local"
    app.mount("/console/assets", StaticFiles(directory=ui / "assets"), name="assets")

    @app.get("/console/")
    @app.get("/console/api-keys")
    @app.get("/console/overview")
    @app.get("/console/usage")
    @app.get("/console/audit")
    @app.get("/console/models")
    @app.get("/console/settings")
    async def index() -> HTMLResponse:
        """Serve the operator shell without embedding any credential.

        Returns:
            Console HTML with framing disabled.
        """
        html = (
            (ui / "index.html")
            .read_text()
            .replace("<head>", f'<head><meta name="operator-console" content="{mode}">')
        )
        return HTMLResponse(
            html,
            headers={
                "Cache-Control": "no-store",
                "Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                "Referrer-Policy": "no-referrer",
            },
        )

    async def probe_gateway() -> tuple[str, str | None]:
        """Check the configured gateway without forwarding browser credentials.

        Returns:
            Readiness state and the public alias when reported by a ready gateway.
        """
        state = "configuration"
        try:
            connection = load_connection(root)
            if connection.gateway_port != port:
                state = "unknown"
                async with httpx.AsyncClient(trust_env=False, timeout=3) as client:
                    probe = await client.get(connection.base_url + "/readyz")
                body = probe.json()
                if isinstance(body, dict):
                    if probe.status_code == 200 and body.get("ready") is True:
                        model = body.get("model")
                        return "ready", model if isinstance(model, str) else None
                    elif probe.status_code == 503 and body.get("ready") is False:
                        state = "waiting"
        except httpx.ConnectError:
            state = "offline"
        except (OSError, ValueError, httpx.HTTPError):
            pass
        return state, None

    @app.get("/console/gateway-status")
    async def gateway_status() -> Response:
        """Check loopback readiness without exposing model names.

        Returns:
            A non-cacheable status for the Chat connection form.
        """
        state, _ = await probe_gateway()
        return JSONResponse({"status": state}, headers={"Cache-Control": "no-store"})

    app.mount(
        "/manage",
        operator_app(
            root,
            origin,
            password,
            sessions,
            probe_gateway,
            recipient_origin,
            endpoint,
            provider.issuer if provider else None,
        ),
    )
    app.include_router(chat_routes(root, port))
    return app


def serve(root: Path, cert: Path, key: Path, port: int) -> None:
    """Run one loopback operator listener with ephemeral sessions.

    Args:
        root: Repository containing a built UI.
        cert: Operator certificate for 127.0.0.1.
        key: Corresponding private key.
        port: Dedicated management port.
    Returns:
        None after clean shutdown.
    """
    if not (root / "ui/dist/index.html").is_file():
        raise ValueError("Run make console-build first.")
    if not 1 <= port <= 65535 or port == 8001:
        raise ValueError("Select a valid management port other than 8001.")
    provider = configured_provider()
    password = "" if provider else secrets.token_urlsafe(32)
    config = uvicorn.Config(
        console(root, port, password, provider=provider),
        host="127.0.0.1",
        port=port,
        ssl_certfile=str(cert),
        ssl_keyfile=str(key),
        proxy_headers=False,
        access_log=False,
    )
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("127.0.0.1", port))
            listener.listen(config.backlog)
        except OSError as exc:
            if exc.errno == errno.EADDRINUSE:
                raise ValueError(
                    f"Port {port} is already in use. Reuse the running console or set CONSOLE_PORT to a free port."
                ) from exc
            raise
        config.load()
        if password:
            with open("/dev/tty", "w") as terminal:
                print(
                    f"https://127.0.0.1:{port}/console/\nOperator credential for this run: {password}",
                    file=terminal,
                )
        uvicorn.Server(config).run(sockets=[listener])
