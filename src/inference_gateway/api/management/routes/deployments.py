"""Register approved model deployment operations."""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from inference_gateway.access.store import record_event
from inference_gateway.identity.sessions import Session
from inference_gateway.operations.deployments import Deployments

from ..auth import OperatorGuard
from . import HEADERS


class DeploymentRequest(BaseModel):
    """Only allow a pre-approved profile and its confirmed fingerprint."""

    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=128)
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    operation: str = Field(pattern=r"^[a-f0-9-]{36}$")


def register(
    private: APIRouter, guard: OperatorGuard, directory: Path, root: Path
) -> None:
    """Register approved model deployment operations.

    Args:
        private: Router protected by the shared operator guard.
        guard: Session and browser request checks.
        directory: Local credential and audit store.
        root: Installation root.
    Returns:
        None after attaching the handlers.
    """
    jobs = Deployments(root)

    @private.get("/deployments")
    @private.post("/deployments")
    async def deployments(
        request: Request, session: Session = Depends(guard.authorize)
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
