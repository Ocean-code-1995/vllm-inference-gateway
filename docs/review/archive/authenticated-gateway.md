# Plan for the authenticated inference API

Implementation branch — `feat/authenticated-gateway`. Applications keep a stable OpenAI-compatible base URL and supply their own gateway key. The current [smoke client](../../../scripts/smoke_stream.py) becomes the first external consumer. The Elumena review confirmed the OpenAI chat contract. Its JSON-only event parser discards `[DONE]`. Relay SSE bytes incrementally, preserve terminal markers, and surface an interrupted response as incomplete. Disconnecting Stop must release the upstream generation slot. Keep request IDs available to clients and use inline image content.

## Review status

Accepted by the repository owner on 2026-12-10. See the [public API contract](../../handbook/operations/gateway-api.md#public-api-contract). The [startup guide](../../handbook/operations/startup.md) covers key issuance, revocation and the authenticated smoke command.

- All 26 local tests passed in the project environment and on Python 3.10. Fake-upstream checks cover validation before dispatch, revocation, per-key admission, incremental delivery before completion, cancellation, and interruption after the first delta. Static typing passed.
- On the M4 MacBook Air with vLLM Metal 0.34.0 and cached `mlx-community/Qwen3-0.6B-4bit` revision `73e3e38d981303bc594367cd910ea6eb48349da8`, discovery, capabilities, JSON chat and repeated startup passed. The final count-to-five smoke request returned 10 content chunks and `[DONE]` in 0.54 seconds. Both listeners rejected unauthenticated model discovery. The engine rejected the gateway client credential, and revocation prevented reuse at the gateway.
- The API image built successfully. Docker Compose with a temporary CPU stub verified readiness, authenticated inference and zero published engine ports. Live NVIDIA generation and two-image semantic acceptance remain in the [hardware checklist](../../todos/hardware-acceptance.md).

After the settings and error-response refactor, the suite passed all 27 tests, including nondefault admission limits and discovery timeouts.

## Public contract

| Method and route | Access and result |
| --- | --- |
| GET /healthz | Infrastructure probe. Minimal process liveness, independent of model loading. |
| GET /readyz | Infrastructure probe. Return 200 when the expected upstream model is available and 503 while unavailable. |
| GET /v1/models | Authenticated. Return served model IDs in the standard discovery envelope. |
| POST /v1/chat/completions | Authenticated. Support ordinary JSON and incremental SSE for text and supported image-plus-text messages. |
| GET /gateway/v1/models/{alias}/capabilities | Authenticated. Report input kinds, image count limit, context limit and streaming support for the deployment. Capture the full model ID as a path, including slashes. Test IDs containing a slash. |

Accept inline PNG and JPEG for the first image release. Validate decoded type, image count, byte and pixel limits before inference. Reject image parts on text-only profiles. Keep audio, video, remote URL fetching and model-management operations outside the initial API. Record exact request limits and error examples alongside the implemented contract. See [vLLM multimodal inputs](https://docs.vllm.ai/en/stable/features/multimodal_inputs/).

## Chat message content

Define one Pydantic `ChatCompletionRequest` in `src/inference_gateway/api/inference/schemas/chat.py`. A user message accepts either a plain string, such as `"content": "Hello"`, or an ordered list of content items. Use each item's `type` field to select its schema and keep the field validators beside the models.

| Python type | Meaning | OpenAI-compatible JSON item |
| --- | --- | --- |
| `TextMessageContent` | Text the user sends, such as a question or caption | `{"type": "text", "text": "What does this sign say?"}` |
| `ImageMessageContent` | One image attached to the same message | `{"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}` |

The ellipsis stands for the encoded image bytes. A question and its photo travel in one message, with both items in the order the client supplied. The `image_url.url` field accepts an inline PNG or JPEG data URL.

After authentication, validate the message shape, then check the selected deployment's capabilities. Accept plain text on both text-only and vision-language deployments. If a valid message contains an image, return HTTP 400 on a text-only deployment before calling vLLM. On an image-capable deployment, enforce its image limits and forward the ordered content through the same chat route, upstream client, and streaming implementation.

## Implemented limits and client behavior

The gateway binds to loopback on port 8000. Apple uses a separately credentialed engine on loopback port 8001. Compose publishes only the gateway port. The launcher checks for a client verifier before starting inference.

| Setting | Initial value |
| --- | --- |
| Per-key admission, single gateway worker | 60 authenticated requests per rolling minute, two concurrent chat requests |
| Chat request body | 8 MiB, 30 seconds to receive |
| Image | Inline PNG or JPEG, 4 MiB decoded, four million pixels, one frame per image |
| Images per request | Active profile limit; image capability is advertised after the background deployment probe succeeds |
| Upstream transport | 3 seconds to connect or acquire a connection, 15 seconds to write, 90 seconds of read inactivity |

Supply the full model ID in capability lookup, including its slash. Use `stream: true` for incremental SSE. Each response has an `X-Request-ID`. Before streaming begins, errors use an `error` object and `request_id`. For example, a missing bearer key returns HTTP 401 with `error.message` set to `Invalid bearer key.`. A stream that ends before `[DONE]` is incomplete.

## Implementation

1. Give the gateway ownership of public port 8000. On NVIDIA, put the gateway and engine on a private Compose network with only the gateway port published. On Apple, use a private loopback upstream port and a separate upstream credential. Update the launcher's internal probes and smoke client's public URL independently. Expose only the planned routes. See the [vLLM security guide](https://docs.vllm.ai/en/stable/usage/security/).
2. Organize a small FastAPI service by HTTP routes, authentication/admission, upstream HTTP transport and deployment capabilities. Use opaque, revocable per-client keys. Provide an operator flow to issue and revoke keys, store verifiers, and log only key IDs and request IDs. Refuse inference startup without valid auth configuration. Require TLS for network exposure and limit probe visibility to infrastructure.
3. Authenticate before expensive parsing or dispatch. Enforce body-size, per-key rate and concurrent-generation limits. Use an OpenAI-style error body with a request ID. Distinguish invalid credentials (401), unsupported inputs (400), oversized bodies (413), exhausted quota (429), and unavailable inference (503). Keep prompts, image payloads and secrets out of logs. See [OWASP REST security guidance](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html).
4. Use one asynchronous upstream client with bounded connect and read timeouts. Relay SSE incrementally. On client disconnect or timeout, close the upstream response and release admission capacity. Preserve upstream completion and error semantics. An interrupted stream must never acquire a fabricated success marker. See [HTTPX streaming](https://www.python-httpx.org/async/#streaming-responses).

## Verification and rollout

Use a fake upstream that records requests and disconnects. Assert unauthorized requests never reach it, revoked credentials stop working, and capacity is released after success, timeout and cancellation. Delay the final event and prove the first content delta reaches the client before completion. Exercise ordinary JSON, upstream failure before headers and interruption after headers.

Test the same plain-text prompt against both deployment types. Send a question and an inline image together and assert that the fake upstream receives both items in order on an image-capable deployment. Repeat against a text-only deployment and assert HTTP 400 and zero upstream calls. Cover malformed content items and remote image URLs at the request boundary.

On the M4, rerun `make smoke-stream` through the public bearer-authenticated route. Verify the upstream rejects direct unauthenticated inference. Repeat network isolation checks on the NVIDIA deployment. For vision acceptance, use two known images and the same question and verify the answers reflect the image. Keep image support unverified on each target until exercised there.

Roll back a failed gateway rollout by restoring the previous known-good configuration on loopback. Keep the public listener closed during recovery so loss of authentication cannot expose inference.
