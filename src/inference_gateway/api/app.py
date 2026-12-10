"""Build the single-worker gateway for one immutable serving profile."""

import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from starlette.exceptions import HTTPException

from ..profiles.models import ModelServingProfile, parse_profile
from .admission import Admission, failure
from .auth import require_keys
from .routes import chat, health, models
from .upstream import Engine


def create_app(
    profile: ModelServingProfile, keys: Path, client: httpx.AsyncClient
) -> FastAPI:
    """Construct the API around an owned upstream client.

    Args:
        profile: Active model settings.
        keys: Directory of revocable client verifiers.
        client: Private upstream connection pool, closed at shutdown.
    Returns:
        Configured FastAPI application.
    """
    engine = Engine(client, profile)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Fail closed at startup and release connections at shutdown.

        Args:
            app: Application entering service.
        Yields:
            Control to the request loop after credential validation.
        """
        async with client:
            require_keys(keys)
            async with anyio.create_task_group() as tasks:
                tasks.start_soon(engine.monitor)
                try:
                    yield
                finally:
                    tasks.cancel_scope.cancel()

    app = FastAPI(
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,
    )
    app.add_middleware(Admission, keys=keys)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> Response:
        """Report invalid fields without reflecting user data.

        Args:
            request: Current request.
            exc: Schema validation failure.
        Returns:
            Safe validation response.
        """
        return failure(400, "Invalid chat request.", request.state.request_id)

    @app.exception_handler(HTTPException)
    async def routing_error(request: Request, exc: HTTPException) -> Response:
        """Format routing errors consistently.

        Args:
            request: Current request.
            exc: HTTP routing error.
        Returns:
            Gateway error response.
        """
        return failure(
            exc.status_code, "Request unavailable.", request.state.request_id
        )

    app.state.engine = engine
    app.include_router(health.router)
    app.include_router(models.router)
    app.include_router(chat.router)
    return app


def from_environment() -> FastAPI:
    """Load immutable deployment settings supplied by the launcher.

    Returns:
        Gateway with a credentialed, timeout-bounded private HTTP client.
    """
    settings = json.loads(Path(os.environ["GATEWAY_CONFIG"]).read_text())
    profile = parse_profile(settings["profile"], settings["target"])
    secret = Path(os.environ["GATEWAY_UPSTREAM_KEY_FILE"]).read_text().strip()
    if not secret:
        raise ValueError("Missing private upstream credential.")
    client = httpx.AsyncClient(
        base_url=os.environ["GATEWAY_UPSTREAM_URL"],
        trust_env=False,
        headers={"Authorization": f"Bearer {secret}"},
        timeout=httpx.Timeout(90, connect=3, pool=3, write=15),
    )
    return create_app(profile, Path(os.environ["GATEWAY_KEYS"]), client)
