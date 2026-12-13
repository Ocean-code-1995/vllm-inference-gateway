"""JSON and incremental SSE chat completions."""

import json
import logging
import sqlite3

import anyio
import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from inference_gateway.access.usage import reserve
from inference_gateway.observability.events import emit

from ..errors import failure, upstream_reason
from ..request_diagnostics import RequestDiagnostics
from ..schemas.chat import ChatCompletionRequest
from ..stream_stats import StreamStats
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
    error = await validate_input(payload, engine, details)
    if error is not None:
        return error
    value = await count_prompt(payload, request)
    return JSONResponse({"prompt_tokens": value}) if isinstance(value, int) else value


async def count_prompt(
    payload: ChatCompletionRequest, request: Request
) -> int | Response:
    """Bound internal and explicit template counting independently of generation.

    Args:
        payload: Validated model conversation.
        request: Gateway request holding deployment state.
    Returns:
        Prompt length in tokens or an HTTP error.
    """
    counts = request.app.state.counts
    try:
        counts.acquire_nowait()
    except anyio.WouldBlock:
        return failure(
            503,
            "Token counting capacity exhausted.",
            request.state.request_id,
            reason="count_capacity",
        )
    try:
        return await engine_count(payload, request)
    finally:
        counts.release()


async def engine_count(
    payload: ChatCompletionRequest, request: Request
) -> int | Response:
    """Query the private tokenizer with the generation template.

    Args:
        payload: Validated conversation.
        request: Authenticated gateway request.
    Returns:
        Nonnegative count or a safe error response.
    """
    engine = request.app.state.engine
    details = request.state.diagnostics
    rid = details.request_id
    body = payload.model_dump(
        include={"model", "messages", "chat_template_kwargs"}, exclude_none=True
    )
    try:
        result = await engine.client.post(
            "/tokenize", json=body, headers={"x-request-id": rid}
        )
        if result.status_code == 429:
            return failure(
                429, "Tokenizer busy. Retry with backoff.", rid, reason="upstream_busy"
            )
        result.raise_for_status()
        count = result.json()["count"]
        if type(count) is int and count >= 0:
            return count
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
    limits = request.app.state.limits
    identity = request.state.identity
    if payload.max_tokens and payload.max_tokens > limits.max_output_tokens:
        return failure(
            400, "Output limit exceeds deployment maximum.", rid, reason="output_limit"
        )
    prompt = await count_prompt(payload, request)
    if isinstance(prompt, Response):
        return prompt
    remaining = engine.profile.max_model_len - prompt
    ceiling = payload.max_tokens or min(
        remaining, limits.default_output_tokens, limits.max_output_tokens
    )
    if ceiling <= 0 or ceiling > remaining:
        return failure(
            400, "Insufficient context for this request.", rid, reason="context_limit"
        )
    payload = payload.model_copy(update={"max_tokens": ceiling})
    try:
        if not await run_in_threadpool(
            reserve, request.app.state.usage, identity, rid, prompt, ceiling
        ):
            return failure(
                429, "Account token budget exhausted.", rid, reason="token_budget"
            )
        request.state.reserved = True
    except (OSError, sqlite3.Error):
        return failure(
            503, "Usage accounting unavailable.", rid, reason="usage_unavailable"
        )
    details.stream = payload.stream
    emit(
        "chat_started",
        logging.INFO,
        request_id=rid,
        target=details.target,
        model=details.model,
        stream=details.stream,
    )
    outgoing_body = payload.model_dump(exclude_none=True, exclude_unset=True)
    hide_usage = payload.stream and not (
        payload.stream_options and payload.stream_options.include_usage
    )
    if hide_usage:
        outgoing_body["stream_options"] = {"include_usage": True}
    outgoing = client.build_request(
        "POST",
        "/v1/chat/completions",
        headers={"x-request-id": rid},
        json=outgoing_body,
    )
    try:
        response = await client.send(outgoing, stream=True)
    except httpx.HTTPError as exc:
        if isinstance(
            exc, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
        ):
            request.state.no_generation = True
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
        return UpstreamStream(response, StreamStats(details), hide_usage)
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
        if response.status_code in {400, 413, 429}:
            request.state.no_generation = True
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
