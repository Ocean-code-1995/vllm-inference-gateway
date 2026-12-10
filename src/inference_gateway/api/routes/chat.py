"""JSON and incremental SSE chat completions."""

import anyio
import httpx
from fastapi import APIRouter, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from ..admission import failure
from ..schemas.chat import ChatCompletionRequest
from ..upstream import Engine, UpstreamStream

router = APIRouter()


@router.post("/v1/chat/completions")
async def chat(payload: ChatCompletionRequest, request: Request) -> Response:
    """Dispatch a validated request and preserve upstream completion semantics.

    Args:
        payload: Parsed chat request.
        request: Authenticated request.
    Returns:
        A JSON completion, SSE relay, or safe pre-dispatch error.
    """
    engine: Engine = request.app.state.engine
    profile = engine.profile
    client = engine.client
    rid = request.state.request_id
    try:
        await run_in_threadpool(payload.validate_deployment, profile)
    except ValueError as exc:
        return failure(400, str(exc), rid)
    if profile.inputs == "text-image" and not engine.vision_verified:
        return failure(503, "Vision deployment is awaiting readiness.", rid)
    outgoing = client.build_request(
        "POST",
        "/v1/chat/completions",
        headers={"x-request-id": rid},
        json=payload.model_dump(exclude_none=True, exclude_unset=True),
    )
    try:
        response = await client.send(outgoing, stream=True)
    except httpx.HTTPError:
        return failure(503, "Model unavailable.", rid)
    if (
        response.is_success
        and payload.stream
        and response.headers.get("content-type", "").split(";")[0]
        == "text/event-stream"
    ):
        return UpstreamStream(response)
    try:
        if response.is_success and not payload.stream:
            return Response(await response.aread(), media_type="application/json")
        if response.status_code in {400, 413, 429}:
            return failure(response.status_code, "Model declined this request.", rid)
        return failure(503, "Model unavailable.", rid)
    except httpx.HTTPError:
        return failure(503, "Model response interrupted.", rid)
    finally:
        with anyio.CancelScope(shield=True):
            await response.aclose()
