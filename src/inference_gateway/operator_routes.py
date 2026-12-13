"""Authenticated console endpoints, isolated from inference and recipient requests."""

import re
import secrets
import sqlite3
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from .access_store import audit_events, record_event
from .api.auth import has_access
from .api.usage import report
from .collections import Invitation, cancel_invitation, history, invite
from .config.loader import load_settings
from .credentials import manage
from .deployments import Deployments
from .grants import Account, Key
from .operator_identity import Session, establish, host_actor

HEADERS = {"Cache-Control": "no-store"}


class DeploymentRequest(BaseModel):
    """Only allow a pre-approved profile and its confirmed fingerprint."""

    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=128)
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    operation: str = Field(pattern=r"^[a-f0-9-]{36}$")


class Change(BaseModel):
    """Only explicit management actions can cross the operator boundary."""

    model_config = ConfigDict(extra="forbid")
    action: Literal["create", "update", "disable", "issue", "rotate", "revoke", "edit"]
    subject: str = Field(default="", max_length=64)
    operation: str = Field(min_length=16, max_length=64)
    policy: Account | None = None
    key: Key | None = None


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
    jobs = Deployments(root)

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

    def verify_write(request: Request) -> None:
        """Restrict browser mutations before accepting any body.

        Args:
            request: Incoming management request.
        Returns:
            None for a bounded same-origin JSON request.
        """
        if (
            request.headers.get("origin") != origin
            or request.headers.get("content-type") != "application/json"
        ):
            raise HTTPException(403)
        size = request.headers.get("content-length", "")
        if not size.isdecimal() or len(size) > 6 or int(size) > 65536:
            raise HTTPException(413)

    def current(request: Request) -> Session:
        """Resolve the current operator, expiring stale sessions.

        Args:
            request: Browser request carrying the session cookie.
        Returns:
            A valid session or a 401 error.
        """
        now = time.monotonic()
        for sid in [k for k, v in sessions.items() if v.expires <= now]:
            del sessions[sid]
        session = sessions.get(request.cookies.get("gateway_operator", ""))
        if session is None:
            raise HTTPException(401)
        return session

    @app.post("/login")
    async def login(request: Request) -> Response:
        """Exchange the local launch credential for a session.

        Args:
            request: Bounded local login attempt.
        Returns:
            Rotated session cookie when the supplied credential matches.
        """
        verify_write(request)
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
            sessions,
            request.cookies.get("gateway_operator", ""),
            actor,
            "platform",
        )
        return response

    async def authorize(request: Request) -> Session:
        """Check session, origin and CSRF before dispatching a protected operation.

        Args:
            request: Authenticated request, optionally with a JSON body.
        Returns:
            Session rechecked after reading a potentially slow upload.
        """
        session = current(request)
        if request.method == "POST":
            verify_write(request)
            if request.headers.get("x-csrf-token") != session.csrf:
                raise HTTPException(403)
            await request.body()
            current(request)
        return session

    private = APIRouter(dependencies=[Depends(authorize)])

    async def writer(session: Session = Depends(authorize)) -> Session:
        """Limit access changes to authorized administrators.

        Args:
            session: Valid operator identity.
        Returns:
            Authorized writer, or a recorded denial.
        """
        if session.role == "auditor":
            await run_in_threadpool(
                record_event, directory, session.actor, "change", "access", "denied"
            )
            raise HTTPException(403)
        return session

    @private.post("/logout")
    async def logout(
        request: Request, session: Session = Depends(authorize)
    ) -> Response:
        """Invalidate the local session before recording sign-out.

        Args:
            request: Browser carrying the operator cookie.
            session: Authenticated identity.
        Returns:
            Cookie deletion response.
        """
        sessions.pop(request.cookies["gateway_operator"], None)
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
        current(request)
        if request.url.path.endswith("/model"):
            return JSONResponse({"model": model}, headers=HEADERS)
        grants = bool(model and await run_in_threadpool(has_access, directory, model))
        return JSONResponse(
            {"status": state, "model": model, "access": grants}, headers=HEADERS
        )

    @private.get("/deployments")
    @private.post("/deployments")
    async def deployments(
        request: Request, session: Session = Depends(authorize)
    ) -> Response:
        """Inspect launches or submit a confirmed platform operation.

        Args:
            request: Read or launch request.
            session: Authenticated operator.
        Returns:
            Current deployment journal and approved choices.
        """
        if request.method == "POST":
            if session.role != "platform":
                await run_in_threadpool(
                    record_event,
                    directory,
                    session.actor,
                    "deploy",
                    "profile",
                    "denied",
                )
                raise HTTPException(403)
            command = DeploymentRequest.model_validate_json(await request.body())
            jobs.start(command.name, command.digest, session.actor, command.operation)
        return JSONResponse(jobs.snapshot(), headers=HEADERS)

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
    async def audit(session: Session = Depends(authorize)) -> Response:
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

    @private.get("/inventory")
    async def inventory(
        request: Request, session: Session = Depends(authorize)
    ) -> Response:
        """Supply inventory, collection status and the current CSRF token.

        Args:
            request: Browser request for a fresh inventory.
            session: Active operator session.
        Returns:
            Public grants and optional ledger data without reusable secrets.
        """
        records = await run_in_threadpool(manage, directory, session.actor, "list")
        links = await run_in_threadpool(history, directory)
        try:
            usage = await run_in_threadpool(report, directory.parent / "usage")
        except (OSError, sqlite3.Error):
            usage = None
        current(request)
        return JSONResponse(
            {
                **records,
                "actor": session.actor,
                "role": session.role,
                "endpoint": endpoint,
                "collections": links,
                "managed": bool(issuer),
                "usage": usage,
                "csrf": session.csrf,
                "expiresIn": int(session.expires - time.monotonic()),
            },
            headers=HEADERS,
        )

    @private.post("/cancel")
    async def cancel(request: Request, session: Session = Depends(writer)) -> Response:
        """Cancel an outstanding invitation.

        Args:
            request: JSON collection ID.
            session: Authorized writer.
        Returns:
            Empty acknowledgement after cancellation.
        """
        uid = await request.json()
        if not isinstance(uid, str) or not re.fullmatch("[a-f0-9]{24}", uid):
            raise ValueError
        await run_in_threadpool(cancel_invitation, directory, session.actor, uid)
        return Response(status_code=204)

    @private.post("/invite")
    async def prepare(request: Request, session: Session = Depends(writer)) -> Response:
        """Prepare a pending grant and reveal its collection link once.

        Args:
            request: Approved grant and recipient.
            session: Authorized writer.
        Returns:
            Ephemeral fragment URL for the configured collection origin.
        """
        if not endpoint:
            raise ValueError
        invitation = Invitation.model_validate_json(await request.body())
        receipt = await run_in_threadpool(
            invite, directory, session.actor, invitation, issuer
        )
        receipt["link"] = recipient_origin + "/collect/#" + str(receipt.pop("token"))
        return JSONResponse(receipt, headers=HEADERS)

    @private.post("/change")
    async def change(request: Request, session: Session = Depends(writer)) -> Response:
        """Dispatch a validated account or credential mutation.

        Args:
            request: Explicit change command.
            session: Authorized writer.
        Returns:
            Transaction receipt with a secret only at issuance.
        """
        command = Change.model_validate_json(await request.body())
        result = await run_in_threadpool(
            manage,
            directory,
            session.actor,
            **command.model_dump(exclude={"policy", "key"}),
            policy=command.policy,
            key=command.key,
        )
        return JSONResponse(result, headers=HEADERS)

    app.include_router(private)
    return app
