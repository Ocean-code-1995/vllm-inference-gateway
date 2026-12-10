"""JSON and incremental SSE chat completions."""

import anyio
import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from ..errors import failure
from ..schemas.chat import ChatCompletionRequest
from ..upstream import Engine, UpstreamStream

router = APIRouter()


async def validate_input(payload: ChatCompletionRequest, engine: Engine, rid: str) -> Response | None:
    """Apply deployment limits before generation or tokenization.

    Args:
        payload: Candidate chat input.
        engine: Active deployment.
        rid: Gateway request ID.
    Returns:
        An error response for unsupported input, otherwise None.
    """
    try:
        await run_in_threadpool(payload.validate_deployment, engine.profile)
    except ValueError as exc:
        return failure(400, str(exc), rid)
    if engine.profile.inputs == "text-image" and not engine.vision_verified:
        return failure(503, "Vision deployment is awaiting readiness.", rid)
    return None


@router.post("/gateway/v1/token-count")
async def token_count(payload: ChatCompletionRequest, request: Request) -> Response:
    """Count the next prompt with the deployed engine's chat template.

    Args:
        payload: Conversation, attachments and optional template settings.
        request: Authenticated request.
    Returns:
        Prompt token count or a gateway error when counting is unavailable.
    """
    engine: Engine = request.app.state.engine
    rid = request.state.request_id
    error = await validate_input(payload, engine, rid)
    if error is not None:
        return error
    body = payload.model_dump(include={"model", "messages", "chat_template_kwargs"}, exclude_none=True)
    try:
        result = await engine.client.post("/tokenize", json=body, headers={"x-request-id": rid})
        result.raise_for_status()
        count = result.json()["count"]
        if type(count) is int and count >= 0:
            return JSONResponse({"prompt_tokens": count})
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        pass
    return failure(503, "Token count unavailable.", rid)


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
    client = engine.client
    rid = request.state.request_id
    error = await validate_input(payload, engine, rid)
    if error is not None:
        return error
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
