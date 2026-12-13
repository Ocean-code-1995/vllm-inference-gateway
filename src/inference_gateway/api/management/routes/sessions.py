"""Register local login and authenticated logout."""

import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from inference_gateway.access.store import record_event
from inference_gateway.identity.sessions import Session, host_actor

from ..auth import OperatorGuard, establish
from . import HEADERS


def register(
    app: FastAPI,
    private: APIRouter,
    guard: OperatorGuard,
    directory: Path,
    password: str,
    issuer: str | None,
) -> None:
    """Register local login and authenticated logout.

    Args:
        app: Operator application for unauthenticated login.
        private: Router protected by the shared operator guard.
        guard: Session and browser request checks.
        directory: Local credential and audit store.
        password: Temporary local login credential.
        issuer: Trusted issuer, or None for local access.
    Returns:
        None after attaching the handlers.
    """

    @app.post("/login")
    async def login(request: Request) -> Response:
        """Exchange the local launch credential for a session.

        Args:
            request: Bounded local login attempt.
        Returns:
            Rotated session cookie when the supplied credential matches.
        """
        guard.verify_write(request)
        if issuer or not password:
            raise HTTPException(403)
        value = await request.json()
        if not isinstance(value, str) or not secrets.compare_digest(
            value.encode(), password.encode()
        ):
            raise HTTPException(401)
        actor = host_actor()
        await run_in_threadpool(
            record_event, directory, actor, "login", "local", "success"
        )
        response = JSONResponse({}, headers=HEADERS)
        establish(
            response,
            guard.sessions,
            request.cookies.get("gateway_operator", ""),
            actor,
            "platform",
        )
        return response

    @private.post("/logout")
    async def logout(
        request: Request, session: Session = Depends(guard.authorize)
    ) -> Response:
        """Invalidate the local session before recording sign-out.

        Args:
            request: Browser carrying the operator cookie.
            session: Authenticated identity.
        Returns:
            Cookie deletion response.
        """
        guard.sessions.pop(request.cookies["gateway_operator"], None)
        await run_in_threadpool(
            record_event, directory, session.actor, "logout", session.role, "success"
        )
        response = Response(status_code=204)
        response.delete_cookie(
            "gateway_operator",
            path="/manage",
            secure=True,
            httponly=True,
            samesite="strict",
        )
        return response
