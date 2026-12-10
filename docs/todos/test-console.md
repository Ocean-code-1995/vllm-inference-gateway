# Plan for the TypeScript test console

Proposed branch — `feat/test-console`. An operator should be able to send a prompt or supported image, see chunks arrive, stop generation, and distinguish a successful completion from a broken connection. The console will consume the [public gateway contract](../handbook/operations/gateway-api.md#public-api-contract).

## Review the existing UI first

Reviewed Elumena's local frontend at `157b7a3` with working-tree changes. Use its separation of composer, request client and visible transcript, its stale-turn guard, and its test scenarios for fragmented bytes, partial output and early EOF. Sources under `src/frontend/` include `src/domain/session/chat.ts`, `src/transport/{stream,lifecycle,http}.ts`, `src/transport/stream.test.ts` and `playwright/chat.spec.ts`.

Adapt Stop to abort one request and keep partial text. Use bearer auth, gateway request IDs, OpenAI deltas and the literal `[DONE]` marker. Convert local PNG/JPEG files to inline data URLs. Elumena's thread uploads, dataset state, agent actions, voice support and JSON-only completion protocol are application-specific.

On the console branch, write gateway-specific `typescript` and `react-ui` skills covering strict types, validation at HTTP boundaries, safe rendering, request cancellation and deterministic browser tests. Elumena's license reserves copying rights. Reuse engineering patterns and confirm rights before copying original material.

## Implementation

1. Serve a same-origin operator console. Discover the served model and load its capabilities. Show the resolved model and enable attachments only when image input is supported. Keep an operator-entered key in memory for the tab. A shared hosted console needs its own session design before it can hold server-side credentials.
2. Put HTTP behavior in `ui/src/api/gatewayClient.ts`. Expose `listModels()`, `getCapabilities(modelId)`, and `streamChat(request, signal)`. Keep bearer headers, errors, request IDs and incremental SSE decoding in that module. Support events split across network reads, multiple events in one read, and UTF-8 characters split across chunks. External applications can use existing OpenAI-compatible clients. A separately packaged TypeScript SDK can be considered when another app needs this module.
3. Build a model selector, prompt, conditional image attachment, Send, Stop and a response area. Use an AbortController for Stop. Show time to first visible text, elapsed time, content chunk count, finish reason and request ID. Label chunk counts accurately because a transport event may carry multiple tokens. Mark an early EOF as interrupted. See [browser Fetch streaming and cancellation](https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch).
4. Keep target selection, runtime startup and checkpoint downloads in the launcher. The browser sends the same requests on Apple and NVIDIA.

## Verification and delivery

Use deterministic stream fixtures to test delayed events, fragmented bytes, metadata-only deltas, the terminal marker, an abrupt disconnect and user cancellation. Browser tests should show incremental rendering before completion, avoid mixing a canceled response into the next request, handle 401 and 429 visibly, and keep the key out of persistent storage. Verify a text-only deployment disables image attachment.

Exercise Send and Stop against the authenticated gateway on the M4 and correlate the UI request ID with the gateway log. Check on a verified vision deployment that an attached image reaches inference and influences the answer. Deliver the UI in its own PR so it can be disabled or reverted while programmatic API clients continue working.
