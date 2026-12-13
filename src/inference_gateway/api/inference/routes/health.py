"""Infrastructure probes for the active deployment."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from ..upstream import Engine

router = APIRouter()


@router.get("/healthz")
async def health() -> dict[str, bool]:
    """Report process health.

    Returns:
        Minimal liveness result.
    """
    return {"healthy": True}


@router.get("/readyz")
async def ready(request: Request) -> Response:
    """Return the latest deployment probe result.

    Args:
        request: Probe request for the active deployment.
    Returns:
        Readiness status and the verified alias on success.
    """
    engine: Engine = request.app.state.engine
    if engine.available:
        return JSONResponse({"ready": True, "model": engine.profile.served_model_name})
    return JSONResponse({"ready": False}, status_code=503)
