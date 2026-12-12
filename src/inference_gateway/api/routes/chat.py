"""JSON and incremental SSE chat completions."""

import logging
import json

import anyio
import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from ...observability.events import emit
from ..errors import failure, upstream_reason
from ..stream_stats import StreamStats
from ..request_diagnostics import RequestDiagnostics
from ..schemas.chat import ChatCompletionRequest
from ..upstream import Engine, UpstreamStream

router = APIRouter()


async def validate_input(
    payload: ChatCompletionRequest, engine: Engine, details: RequestDiagnostics
) -> Response | None:
    """Apply deployment limits before generation or tokenization.

    Args:
        payload: Candidate chat input.
        engine: Active deployment.
        details: Request diagnostics shared with the public error response.
    Returns:
        An error response for unsupported input, otherwise None.
    """
    try:
        await run_in_threadpool(payload.validate_deployment, engine.profile)
    except ValueError as exc:
        details.reason = (
            "unknown_model"
            if payload.model != engine.profile.served_model_name
            else "deployment_validation_failed"
        )
        message = (
            "Unknown model. Use an ID returned by GET /v1/models."
            if details.reason == "unknown_model"
            else str(exc)
        )
        return failure(400, message, details.request_id, reason=details.reason)
    if engine.profile.inputs == "text-image" and not engine.vision_verified:
        details.reason = "vision_not_ready"
        return failure(
            503,
            "Vision deployment is awaiting readiness. Check /readyz before retrying.",
            details.request_id,
            reason=details.reason,
        )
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
    details: RequestDiagnostics = request.state.diagnostics
    rid = details.request_id
    error = await validate_input(payload, engine, details)
    if error is not None:
        return error
    body = payload.model_dump(
        include={"model", "messages", "chat_template_kwargs"}, exclude_none=True
    )
    try:
        result = await engine.client.post(
            "/tokenize", json=body, headers={"x-request-id": rid}
        )
        result.raise_for_status()
        count = result.json()["count"]
        if type(count) is int and count >= 0:
            return JSONResponse({"prompt_tokens": count})
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        details.reason = upstream_reason(exc)
    if details.reason is None:
        details.reason = "invalid_upstream_response"
    return failure(
        503,
        "Token count unavailable. Check /readyz before retrying.",
        rid,
        reason=details.reason,
    )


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
    details: RequestDiagnostics = request.state.diagnostics
    rid = details.request_id
    error = await validate_input(payload, engine, details)
    if error is not None:
        return error
    details.stream = payload.stream
    emit(
        "chat_started",
        logging.INFO,
        request_id=rid,
        target=details.target,
        model=details.model,
        stream=details.stream,
    )
    outgoing = client.build_request(
        "POST",
        "/v1/chat/completions",
        headers={"x-request-id": rid},
        json=payload.model_dump(exclude_none=True, exclude_unset=True),
    )
    try:
        response = await client.send(outgoing, stream=True)
    except httpx.HTTPError as exc:
        details.reason = upstream_reason(exc)
        return failure(
            503,
            "Model unavailable. Check /readyz before retrying.",
            rid,
            reason=details.reason,
        )
    if (
        response.is_success
        and payload.stream
        and response.headers.get("content-type", "").split(";")[0]
        == "text/event-stream"
    ):
        return UpstreamStream(response, StreamStats(details))
    try:
        if response.is_success and not payload.stream:
            raw = await response.aread()
            try:
                result = json.loads(raw)
                usage = result.get("usage") if isinstance(result, dict) else None
                count = (
                    usage.get("completion_tokens") if isinstance(usage, dict) else None
                )
                if type(count) is int and count >= 0:
                    details.output_tokens = count
            except (ValueError, RecursionError):
                details.reason = "invalid_upstream_response"
                return failure(
                    503, "Invalid model response.", rid, reason=details.reason
                )
            return Response(raw, media_type="application/json")
        details.reason = (
            "upstream_http_error"
            if not response.is_success
            else "invalid_upstream_response"
        )
        if response.status_code == 429:
            details.reason = "upstream_busy"
            return failure(
                429,
                "The model server is busy. Retry with backoff.",
                rid,
                reason=details.reason,
            )
        if response.status_code in {400, 413}:
            details.reason = "upstream_rejected"
            return failure(
                response.status_code,
                "Model declined this request. Check its size and generation settings.",
                rid,
                reason=details.reason,
            )
        return failure(
            503,
            "Model unavailable. Check /readyz before retrying.",
            rid,
            reason=details.reason,
        )
    except httpx.HTTPError as exc:
        details.reason = upstream_reason(exc)
        return failure(503, "Model response interrupted.", rid, reason=details.reason)
    finally:
        with anyio.CancelScope(shield=True):
            await response.aclose()
