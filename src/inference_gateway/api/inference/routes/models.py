"""Authenticated model discovery and capabilities."""

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from ..errors import failure, upstream_reason
from ..request_diagnostics import RequestDiagnostics
from ..upstream import Engine

router = APIRouter()


@router.get("/v1/models")
async def models(request: Request) -> Response:
    """Discover the active model.

    Args:
        request: Authenticated request.
    Returns:
        OpenAI discovery envelope or an availability error.
    """
    engine: Engine = request.app.state.engine
    diagnostics: RequestDiagnostics = request.state.diagnostics
    try:
        cards = await engine.models()
        if cards:
            return JSONResponse(
                {
                    "object": "list",
                    "data": [
                        {
                            k: v
                            for k, v in card.items()
                            if k
                            in {"id", "object", "created", "owned_by", "max_model_len"}
                        }
                        for card in cards
                    ],
                }
            )
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        diagnostics.reason = upstream_reason(exc)
    return failure(
        503,
        "Model unavailable. Check /readyz before retrying.",
        request.state.request_id,
        reason=diagnostics.reason,
    )


@router.get("/gateway/v1/models/{alias:path}/capabilities")
async def capabilities(alias: str, request: Request) -> Response:
    """Describe verified input modalities for a slash-safe model ID.

    Args:
        alias: Full model identifier.
        request: Authenticated request.
    Returns:
        Deployment capabilities, or a missing-model error.
    """
    engine: Engine = request.app.state.engine
    profile = engine.profile
    if alias != profile.served_model_name:
        request.state.diagnostics.reason = "unknown_model"
        return failure(
            404,
            "Unknown model. Use an ID returned by GET /v1/models.",
            request.state.request_id,
            reason="unknown_model",
        )
    return JSONResponse(
        {
            "model": alias,
            "inputs": ["text", "image"] if engine.vision_verified else ["text"],
            "images_per_request": profile.images_per_request
            if engine.vision_verified
            else 0,
            "max_model_len": profile.max_model_len,
            "streaming": True,
        }
    )
