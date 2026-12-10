"""Authenticated model discovery and capabilities."""

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from ..admission import failure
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
    try:
        cards = await engine.models()
        if cards:
            return JSONResponse({"object": "list", "data": cards})
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        pass
    return failure(503, "Model unavailable.", request.state.request_id)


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
    if alias != profile.model:
        return failure(404, "Unknown model.", request.state.request_id)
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
