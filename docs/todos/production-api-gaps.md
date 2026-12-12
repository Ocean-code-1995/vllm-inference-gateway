# Close the single-node production API gaps

## 1. Client errors and retry guidance

Implemented on the feature branch and ready for review. The gateway contract tests verify the rolling-window delay and successful retry, active-slot and upstream rejections without a guessed delay, safe validation messages, authentication and matching request IDs.

First delivery on `feat/api-error-guidance`. Add a stable reason to pre-stream errors while preserving numeric codes, HTTP status, safe messages, request IDs and authentication challenges. Give different instructions for a full rolling window, exhausted per-key concurrency and an upstream rejection. Calculate the retry delay only when the gateway knows when capacity becomes available. Verify the public HTTP responses, absence of request data and the existing partial-stream cancellation contract. Document client behavior in the gateway handbook.

## 2. Output-token policy

Add operator-configurable default and maximum output budgets. Keep the public model's context limit authoritative. Define how omitted limits fit the available context, reject excessive explicit limits with a stable reason, and document the effective settings. Verify short and near-full prompts, omitted and explicit limits, direct API and console calls, and streaming and non-streaming responses.

## 3. Shared capacity

Add a configurable deployment-wide generation limit alongside per-key admission. Give token counting a separate bounded allowance. Return 503 for deployment saturation and retain 429 for per-key exhaustion. Test multiple independent keys at capacity, simultaneous count requests and release after completion, disconnect, timeout and upstream failure.

## 4. Hardware and operational acceptance

Use the [NVIDIA checklist](live-nvidia-console.md) and [vision checklist](live-vision.md). Measure short and long requests at single-client and concurrent load, first-text and end-to-end latency, and slot release on cancellation. Record hardware, driver, runtime, model revision, workload and settings before selecting production defaults. Before remote access, verify TLS at the proxy and private engine isolation. Use the measurements to decide whether to add a total generation deadline or per-key token-throughput budgets.

Keep this plan active until the open slices have acceptance evidence. Update the [gateway handbook](../handbook/operations/gateway-api.md#limits-and-errors) as each public contract ships.
