# Verify a single-node release on target hardware

Use this checklist for each supported target. Record the release, OS, chip or GPU, memory, driver where applicable, runtime versions, image digest where relevant, model revision, context and image limits, gateway settings, prompts and concurrency. Keep Apple and NVIDIA results separate. Record the date, evidence and any failures for each run.

Apple M4 text inference, streaming, cached restart, key collection and data recovery have [local evidence](customer-deployment.md#apple-site-01-observations-2026-12-13). The [console review](../review/archive/test-console.md) and [policy review](../review/archive/typed-configuration.md) document earlier checks. The remaining items below require separate evidence.

## Startup and recovery

- [ ] **Apple Metal** Measure cold startup with a disposable empty cache. Compare against a cached launch of the same revision. Record the macOS version and unified memory size.
- [ ] **Both targets** Confirm local readiness, authenticated discovery and a streamed reply agree on the public alias. Confirm the engine remains private. Check application HTTPS and blocked administration and probe routes using the [site checklist](customer-deployment.md#deployment-checks-for-the-target-site) before remote access.

## NVIDIA console

- [ ] Deploy with an empty disposable cache and `public-model-name: chat-model`. Record cold and cached launch times. Change a serving limit, relaunch the same revision and verify the new limit and reuse of cached weights.
- [ ] Confirm incremental text in Chat and compare the output-token badge with final stream usage. Run two concurrent requests with distinct prompts. Verify independent replies, terminal `[DONE]` markers, and final gateway events matched by request ID. Check both engine and gateway logs in the terminal follower.
- [ ] On the test host, restart Docker and repeat the authenticated request without interactive setup. Verify the engine has no published port.

## Policy-only restart

Use the [launcher settings](../handbook/operations/startup.md#configure-the-gateway) and [gateway policy](../handbook/operations/gateway-api.md#gateway-policy). Record the running engine PID or container ID and read timeout. Change only `GATEWAY_TIMEOUTS__READ` and relaunch. Check the effective gateway snapshot for the new timeout, confirm the engine identity is unchanged and run `make smoke-stream` with an authorized key. Restore the original setting and relaunch.

- [ ] Apple Metal
- [ ] NVIDIA Docker

## API capacity and output limits

The [API contract](../handbook/operations/gateway-api.md#limits-and-errors) describes the implemented controls. Check the following on each target before choosing production defaults.

- [ ] Send short and near-context-limit prompts through the API and console. Exercise streaming and non-streaming API calls. Compare omitted, valid and excessive output limits with the configured policy and remaining context.
- [ ] Use independent keys to saturate shared generation capacity. Exercise simultaneous token counts separately. Distinguish shared saturation (503) from per-key or account limits (429). Check slot release after completion, cancellation, disconnect, timeout and upstream failure.
- [ ] Measure time to first text and end-to-end latency for short and long requests, alone and under concurrent load. Use these measurements to decide whether a total generation deadline or a per-key token throughput limit is justified.

## Vision

For each target that will advertise image input, start a text-image profile and confirm the gateway passes its image readiness probe before advertising support. Ask the same question about two different known images through the public API. Verify the replies reflect each image and Chat permits attachments. Repeat with a text-only profile and confirm the API rejects images and Chat hides attachments.

- [ ] Apple Metal, if supported by the selected profile
- [ ] NVIDIA Docker, if supported by the selected profile

When accepting a run, link its evidence from the [customer deployment checklist](customer-deployment.md) and update the [startup handbook](../handbook/operations/startup.md) and [gateway policy](../handbook/operations/gateway-api.md#gateway-policy) if the verified behavior or recommended settings change.
