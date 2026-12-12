# Typed deployment configuration

Operators can tune gateway policy across Apple and NVIDIA without editing code or model profiles. Keep existing commands, first-use prompts, loopback isolation and credential storage.

1. Load optional repository-root `.env` and launcher settings with Pydantic Settings. Resolve explicit flags before process variables, then local values and defaults. Test empty Make exports, invalid input, working-directory independence and startup without a file.
2. Keep shared timeout and admission policy in `config/gateway.yaml`. Merge supported nested environment overrides by field. Reject unknown policy keys, nonpositive limits and nonfinite timeouts before model lookup. Report field names without input values. Test precedence and redaction.
3. Keep model settings in validated profiles and private connection details under runtime control. Pass the resolved policy in the immutable deployment snapshot to both runtimes. Verify a policy edit replaces gateway configuration while retaining the engine configuration. Test compatibility with old snapshots.
4. Verify the launcher, API and both runtime adapters with isolated fixtures and run the full suite. Record live hardware checks separately with target, model revision, software versions and workload. Restore the previous policy and restart to recover.

After review, update the [startup guide](../handbook/operations/startup.md) and [gateway reference](../handbook/operations/gateway-api.md) with precedence, units, defaults and restart behavior. Link accepted sections before archiving.

## Verification on refactor/typed-configuration

The [configuration loader](../../src/inference_gateway/config/loader.py) reads the [shared gateway policy](../../config/gateway.yaml) and optional [local overrides](../../.env.example). Apply changes with another startup. The public listener stays on loopback. Apple reserves port 8001 for its private engine.

- All 47 Python tests passed, including simulated launchd and Compose handoffs, legacy snapshot loading and field-level overrides. Ruff and the repository map check passed.
- Both bundled profiles match the previous files byte for byte. The launcher selected the ignored Apple local profile and the NVIDIA default under `model-profiles/`. Tests cover discovery of older local and named profiles.
- New deployments require a complete effective policy. Only older snapshots without a policy use historical values. Repeated YAML keys fail before validation, including inside merged mappings.
- A loopback fixture verified that `make smoke-stream` still receives two chunks and the terminal event with an invalid target and read timeout.
- The console build and five browser tests passed. Both Vite proxy routes resolved to port 8111 with an override. A temporary loopback fixture verified model discovery, two streaming chunks and the final event through `make smoke-stream`.
- `make start TARGET=apple NON_INTERACTIVE=1 GATEWAY_ADMISSION__CONCURRENT_CHATS=-2` stopped with a field-specific configuration error before deployment.
- Open hardware check for each target: change one timeout, repeat startup with the same cached revision, verify the gateway picks up the new policy and the engine keeps its process or container ID, then stream a reply.
