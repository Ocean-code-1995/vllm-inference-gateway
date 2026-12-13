"""Authenticated console endpoints, isolated from inference and recipient requests."""

import sqlite3
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse, Response

from inference_gateway.identity.sessions import Session

from .auth import OperatorGuard
from .routes import HEADERS, credentials, deployments, monitoring
from .routes import sessions as session_routes


def operator_app(
    root: Path,
    origin: str,
    password: str,
    sessions: dict[str, Session],
    probe: Callable[[], Awaitable[tuple[str, str | None]]],
    recipient_origin: str,
    endpoint: str | None,
    issuer: str | None,
) -> FastAPI:
    """Register operator endpoints behind a shared session and write guard.

    Args:
        root: Installation containing host configuration and state.
        origin: Allowed browser origin for writes.
        password: Temporary local credential, ignored for managed installations.
        sessions: Server-side operator sessions shared with the SSO callback.
        probe: Asynchronous readiness query to the configured gateway.
        recipient_origin: Approved host for collection links.
        endpoint: Consumer-facing inference URL if configured.
        issuer: Trusted issuer for managed installations, otherwise None.
    Returns:
        Management application mounted under /manage.
    """
    app = FastAPI(
        docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False
    )
    directory = root / ".gateway/keys"

    @app.exception_handler(ValueError)
    @app.exception_handler(sqlite3.IntegrityError)
    @app.exception_handler(sqlite3.Error)
    @app.exception_handler(OSError)
    async def safe_error(request: Request, exc: Exception) -> Response:
        """Hide private validation inputs and database details.

        Args:
            request: Failed operator request.
            exc: Validation or persistence failure.
        Returns:
            Safe client message or temporary storage failure.
        """
        if isinstance(exc, (ValueError, sqlite3.IntegrityError)):
            return JSONResponse(
                {"error": "Check account, expiry, grants and existing IDs."},
                status_code=400,
                headers=HEADERS,
            )
        return Response(status_code=503, headers=HEADERS)

    guard = OperatorGuard(origin, sessions)
    private = APIRouter(dependencies=[Depends(guard.authorize)])
    session_routes.register(app, private, guard, directory, password, issuer)
    deployments.register(private, guard, directory, root)
    monitoring.register(private, guard, directory, root, probe, issuer)
    credentials.register(private, guard, directory, recipient_origin, endpoint, issuer)
    app.include_router(private)
    return app
