"""Register account, key and invitation operations."""

import re
import sqlite3
import time
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from inference_gateway.access.credentials import manage
from inference_gateway.access.grants import Account, Key
from inference_gateway.access.invitations import (
    Invitation,
    cancel_invitation,
    history,
    invite,
)
from inference_gateway.access.store import record_event
from inference_gateway.access.usage import report
from inference_gateway.identity.sessions import Session

from ..auth import OperatorGuard
from . import HEADERS


class Change(BaseModel):
    """Only explicit management actions can cross the operator boundary."""

    model_config = ConfigDict(extra="forbid")
    action: Literal["create", "update", "disable", "issue", "rotate", "revoke", "edit"]
    subject: str = Field(default="", max_length=64)
    operation: str = Field(min_length=16, max_length=64)
    policy: Account | None = None
    key: Key | None = None


def register(
    private: APIRouter,
    guard: OperatorGuard,
    directory: Path,
    recipient_origin: str,
    endpoint: str | None,
    issuer: str | None,
) -> None:
    """Register account, key and invitation operations.

    Args:
        private: Router protected by the shared operator guard.
        guard: Session and browser request checks.
        directory: Local credential and audit store.
        recipient_origin: Approved host for collection links.
        endpoint: Consumer-facing inference URL.
        issuer: Trusted issuer, or None for local access.
    Returns:
        None after attaching the handlers.
    """

    async def writer(session: Session = Depends(guard.authorize)) -> Session:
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

    @private.get("/inventory")
    async def inventory(
        request: Request, session: Session = Depends(guard.authorize)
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
        guard.current(request)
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
