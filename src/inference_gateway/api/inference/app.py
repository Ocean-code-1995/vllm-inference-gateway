"""Build the single-worker gateway for one immutable serving profile."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
import httpx
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles

from inference_gateway.access.store import check_store
from inference_gateway.config.gateway import (
    LEGACY_POLICY,
    AdmissionLimits,
    GatewayPolicy,
    GatewaySettings,
    GatewayTimeouts,
)
from inference_gateway.observability.events import configure_events
from inference_gateway.profiles.models import ModelServingProfile, parse_profile

from .admission import Admission
from .errors import (
    RequestIdMiddleware,
    invalid,
    routing_error,
)
from .routes import chat, health, models
from .upstream import Engine


def create_app(
    profile: ModelServingProfile,
    keys: Path,
    client: httpx.AsyncClient,
    *,
    limits: AdmissionLimits,
    timeouts: GatewayTimeouts,
) -> FastAPI:
    """Construct the API around an owned upstream client.

    Args:
        profile: Active model settings.
        keys: Directory of revocable client verifiers.
        client: Private upstream connection pool, closed at shutdown.
        limits: Validated per-client quotas and request size limit.
        timeouts: Body, discovery and monitor timing policy.
    Returns:
        Configured FastAPI application.
    """
    configure_events()
    engine = Engine(client, profile, timeouts)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Fail closed at startup and release connections at shutdown.

        Args:
            app: Application entering service.
        Yields:
            Control to the request loop after access-store validation.
        """
        async with client:
            check_store(keys)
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
    app.add_middleware(Admission, keys=keys, limits=limits, timeouts=timeouts)

    # Starlette runs the last middleware added first, including on admission failures.
    app.add_middleware(
        RequestIdMiddleware, target=engine.target, model=profile.served_model_name
    )
    app.exception_handler(RequestValidationError)(invalid)
    app.exception_handler(HTTPException)(routing_error)

    app.state.engine = engine
    app.state.limits = limits
    app.state.counts = anyio.CapacityLimiter(limits.max_active_token_counts)
    app.state.usage = keys.parent / "usage"
    app.include_router(health.router)
    app.include_router(models.router)
    app.include_router(chat.router)
    console = Path("ui/dist")
    if console.is_dir():
        app.mount("/console", StaticFiles(directory=console, html=True), name="console")
    return app


def from_environment() -> FastAPI:
    """Load immutable deployment settings supplied by the launcher.

    Returns:
        Gateway with a credentialed, timeout-bounded private HTTP client.
    """
    settings = GatewaySettings()
    deployment = json.loads(settings.deployment_config.read_text())
    if "policy_version" in deployment and deployment["policy_version"] != 2:
        raise ValueError("Unsupported gateway policy version")
    raw = deployment.get("policy")
    if "policy" not in deployment and "policy_version" not in deployment:
        policy = LEGACY_POLICY
    else:
        if not isinstance(raw, dict) or not isinstance(raw.get("admission"), dict):
            raise ValueError("Invalid snapshot policy")
        if "policy_version" not in deployment:
            if set(raw["admission"]) != {
                "requests_per_minute",
                "concurrent_chats",
                "body_bytes",
            }:
                raise ValueError("Invalid unversioned policy")
            raw["admission"] = {
                **LEGACY_POLICY.admission.model_dump(),
                **raw["admission"],
            }
        policy = GatewayPolicy.model_validate(raw)
    profile = parse_profile(deployment["profile"], deployment["target"])
    secret = settings.upstream_key_file.read_text().strip()
    if not secret:
        raise ValueError("Missing private upstream credential.")
    client = httpx.AsyncClient(
        base_url=str(settings.upstream_url),
        trust_env=False,
        headers={"Authorization": f"Bearer {secret}"},
        timeout=policy.timeouts.upstream_timeout(),
    )
    return create_app(
        profile,
        settings.keys,
        client,
        limits=policy.admission,
        timeouts=policy.timeouts,
    )
