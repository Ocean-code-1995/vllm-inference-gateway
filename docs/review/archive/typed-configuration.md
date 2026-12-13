# Typed deployment configuration

Accepted in [PR 10](https://github.com/Ocean-code-1995/vllm-inference-gateway/pull/10). The handbook covers [launcher settings](../../handbook/operations/startup.md#configure-the-gateway), [model profile migration](../../handbook/operations/startup.md#serving-profile-settings) and [gateway policy](../../handbook/operations/gateway-api.md#gateway-policy). [Live restart checks](../../todos/hardware-acceptance.md#policy-only-restart) remain open.

## Verification on refactor/typed-configuration

The [configuration loader](../../../src/inference_gateway/config/loader.py) reads the [shared gateway policy](../../../config/gateway.yaml) and optional [local overrides](../../../.env.example). Apply changes with another startup. The public listener stays on loopback. Apple reserves port 8001 for its private engine.

- All 47 Python tests passed, including simulated launchd and Compose handoffs, legacy snapshot loading and field-level overrides. Ruff and the repository map check passed.
- Both bundled profiles match the previous files byte for byte. The launcher selected the ignored Apple local profile and the NVIDIA default under `model-profiles/`. Tests cover discovery of older local and named profiles.
- New deployments require a complete effective policy. Only older snapshots without a policy use historical values. Repeated YAML keys fail before validation, including inside merged mappings.
- A loopback fixture verified that `make smoke-stream` still receives two chunks and the terminal event with an invalid target and read timeout.
- The console build and five browser tests passed. Both Vite proxy routes resolved to port 8111 with an override. A temporary loopback fixture verified model discovery, two streaming chunks and the final event through `make smoke-stream`.
- `make start TARGET=apple NON_INTERACTIVE=1 GATEWAY_ADMISSION__CONCURRENT_CHATS=-2` stopped with a field-specific configuration error before deployment.
