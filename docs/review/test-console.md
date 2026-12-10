# Plan for the TypeScript test console

Proposed branch — `feat/test-console`. An operator should be able to send a prompt or supported image, see chunks arrive, stop generation, and distinguish a successful completion from a broken connection. The console will consume the [public gateway contract](../handbook/operations/gateway-api.md#public-api-contract).

## Review the existing UI first

Reviewed Elumena's local frontend at `157b7a3` with working-tree changes. Use its separation of composer, request client and visible transcript, its stale-turn guard, and its test scenarios for fragmented bytes, partial output and early EOF. Sources under `src/frontend/` include `src/domain/session/chat.ts`, `src/transport/{stream,lifecycle,http}.ts`, `src/transport/stream.test.ts` and `playwright/chat.spec.ts`.

Adapt Stop to abort one request and keep partial text. Use bearer auth, gateway request IDs, OpenAI deltas and the literal `[DONE]` marker. Convert local PNG/JPEG files to inline data URLs. Elumena's thread uploads, dataset state, agent actions, voice support and JSON-only completion protocol are application-specific.

On the console branch, write gateway-specific `typescript` and `react-ui` skills covering strict types, validation at HTTP boundaries, safe rendering, request cancellation and deterministic browser tests. Elumena's license reserves copying rights. Reuse engineering patterns and confirm rights before copying original material.

## Model Test Chat

Open **Model Test Chat** on a dedicated gateway-key screen. After connection, show the Elumena-style chat column with centered starter cards, a bottom composer and the draft context count immediately below it. Use Elumena’s auto-growing composer with inline controls. Show first-text latency, output tokens and end-to-end throughput in separate badges beneath each completed answer. Disconnect returns to the key screen. Keep the bearer key and conversation in tab memory. Discover the loaded model, show its name and offer image attachment only for verified image input. New chat clears history and draft. A refresh starts a new session.

Show four editable examples in the empty conversation: explain the sky in two short sentences, extract Berlin and 18°C as JSON, remember Project Juniper and Thursday for a follow-up, and stream ten language-learning tips. Selecting a card fills the composer and leaves Send to the operator.

Send the complete visible history with each turn. Stop aborts that request and keeps its partial answer for follow-ups. Show time to first visible text under the reply. Omit agent traces, tool trees, context compression and automatic pruning.

Count the exact next request (history, draft, attachments and chat template) through an authenticated gateway endpoint backed by the active engine tokenizer. Show used tokens / context window, counting and unavailable states. Reserve 256 tokens for the response and keep over-budget drafts editable with Send disabled.

Render Markdown safely during streaming, including incomplete fences. Use monospace code with copy-original-text actions and highlighting for common language tags. Render standalone JSON objects and arrays as code while preserving original whitespace. Leave malformed output intact. Never execute model output or fetch model-supplied media.

## Completed reply metrics

Request final stream usage and display the runtime's completion token count beside time to first visible text. Show end-to-end tokens per second using the browser interval from sending the request to receiving the terminal marker. Keep stopped and interrupted replies free of final metrics. A completed stream without valid usage retains its text and reports that usage is unavailable. Verify these states with browser fixtures and compare a live Qwen footer with its actual SSE usage.

## Verification and closeout

Exercise fragmented SSE, Stop followed by Send, interrupted responses, memory, capacity warnings, key failures, image capability gating, streamed Python indentation, raw JSON and clipboard fidelity in browser fixtures. Smoke-test the same interface against cached Qwen on the M4. Record outstanding hardware checks and, on acceptance, document access and session behavior in the gateway handbook.

## Implementation evidence

The 28 Python tests and four Chromium fixture tests passed. The strict TypeScript build, Python type check, skill alignment and Docker gateway image build passed. On the M4 MacBook Air, Chromium displayed streamed text and stopped generation from cached `mlx-community/Qwen3-0.6B-4bit` (revision `73e3e38d981303bc594367cd910ea6eb48349da8`, vllm-metal 0.34.0). The tokenizer counted 15 prompt tokens for “Say hello.” with thinking disabled, matching completion usage. Live CUDA inference and a real image turn remain unverified.

For the reply metrics check, Chromium sent “Name three planets in a single sentence.” to the same Qwen deployment on the M4. The stream reported 19 completion tokens and the UI showed first text in 1.36 s, 19 output tokens and 13.0 tokens/s end-to-end. All five browser fixture tests and 28 Python tests passed.

## Pending live NVIDIA test

On a CUDA host, start the NVIDIA deployment and send a streamed completion from the console. Check that the reply arrives incrementally and that its output-token badge matches the final stream usage. Then send two concurrent chat requests with distinct prompts and verify each stream ends with its own reply and `[DONE]`. Record the GPU, driver, runtime version, model revision and prompts when the test is run.
