# Structured terminal logging

On `feat/structured-logging`, let an operator follow a completion from admission to its actual outcome on Apple or NVIDIA. Keep native runtime diagnostics and the existing startup, timeout and detach behavior.

1. Emit JSON gateway events with a timestamp, severity, request ID, target, validated model and bounded diagnostic fields. Hide successful probes and draft counts at normal verbosity. Emit readiness transitions. Exclude credentials, messages, images, request bodies and query strings.
2. Emit a start event on chat dispatch and one final event from the request boundary. Distinguish invalid requests, rate and concurrency limits, disconnects, upstream failures and streams ending before the terminal marker. Report elapsed time and runtime token usage when available. Preserve partial output and resource cleanup.
3. Render gateway events as readable lines in the interactive log follower. Apply severity colors only on a capable terminal and respect NO_COLOR. Show native engine logs alongside gateway logs on both targets. Leave dashboard deployment for a later plan.
4. Verify fragmented streams, errors, safe fields and color behavior with fixtures. Exercise completed and disconnected requests against cached Qwen on the M4 and compare logged usage with the stream. Record hardware limitations. On acceptance update the startup handbook.

## Verification on Apple Silicon

On 2026-12-10, the M4 MacBook Air with 24 GB unified memory served cached `mlx-community/Qwen3-0.6B-4bit` at revision `73e3e38d981303bc594367cd910ea6eb48349da8` with vllm-metal 0.34.0. “Name three planets.” produced 17 output tokens in the final test. The stream and gateway log agreed. First visible content reached the gateway at 1,188 ms and the request finished at 1,264 ms. Closing a second stream after its first text produced one client-disconnected outcome. An invalid key produced one rejected outcome. Neither test prompt nor the temporary client key appeared in the captured gateway log.

The interactive `make start TARGET=apple` follower highlighted a 401 warning in a pseudo-terminal, rendered it plainly under `NO_COLOR=1`, and left the gateway ready after both detachments. Python fixtures cover early EOF, interrupted transport, quota reasons, sanitized unexpected failures, fragmented usage frames and the NVIDIA follower command. Live Docker log collection on a CUDA host remains open.

## Acceptance

Accepted on 2026-12-10. See [Follow live logs](../../handbook/operations/startup.md#follow-live-logs) for operator guidance and the [NVIDIA hardware check](../../todos/hardware-acceptance.md#nvidia-console) for outstanding verification.
