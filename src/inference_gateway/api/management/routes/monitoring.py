"""Register status, configuration and audit queries."""

from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from inference_gateway.access.policy import has_access
from inference_gateway.access.store import audit_events
from inference_gateway.config.loader import load_settings
from inference_gateway.identity.sessions import Session

from ..auth import OperatorGuard
from . import HEADERS


def register(
    private: APIRouter,
    guard: OperatorGuard,
    directory: Path,
    root: Path,
    probe: Callable[[], Awaitable[tuple[str, str | None]]],
    issuer: str | None,
) -> None:
    """Register status, configuration and audit queries.

    Args:
        private: Router protected by the shared operator guard.
        guard: Session and browser request checks.
        directory: Local credential and audit store.
        root: Installation root.
        probe: Query the configured inference gateway.
        issuer: Trusted issuer, or None for local access.
    Returns:
        None after attaching the handlers.
    """

    @private.get("/model")
    @private.get("/status")
    async def status(request: Request) -> Response:
        """Read the active alias and optionally check generation coverage.

        Args:
            request: Model picker or overview request.
        Returns:
            Ready alias and requested coverage information.
        """
        state, model = await probe()
        guard.current(request)
        if request.url.path.endswith("/model"):
            return JSONResponse({"model": model}, headers=HEADERS)
        grants = bool(model and await run_in_threadpool(has_access, directory, model))
        return JSONResponse(
            {"status": state, "model": model, "access": grants}, headers=HEADERS
        )

    @private.get("/settings")
    async def settings() -> Response:
        """Read configured policy without disclosing site secrets.

        Returns:
            Policy for the next launch and operator login mode.
        """
        settings = await run_in_threadpool(load_settings, root)
        return JSONResponse(
            {
                "policy": settings.policy.model_dump(),
                "mode": "sso" if issuer else "local",
            },
            headers=HEADERS,
        )

    @private.get("/audit")
    async def audit(session: Session = Depends(guard.authorize)) -> Response:
        """List recent events for platform administrators and auditors.

        Args:
            session: Authenticated operator.
        Returns:
            Public audit history.
        """
        if session.role == "access":
            raise HTTPException(403)
        return JSONResponse(
            {"events": await run_in_threadpool(audit_events, directory)},
            headers=HEADERS,
        )
