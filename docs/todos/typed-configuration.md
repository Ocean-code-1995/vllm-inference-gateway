# Verify gateway policy changes on live hardware

Follow the [configuration guide](../handbook/operations/startup.md#configure-the-gateway) and [gateway policy reference](../handbook/operations/gateway-api.md#gateway-policy). Automated checks are recorded in the [accepted review](../review/archive/typed-configuration.md).

- [ ] Apple Silicon with vLLM Metal
- [ ] NVIDIA with Docker and vLLM

For each target, record the hardware, driver where applicable, runtime version, cached model revision and workload. Start the model, note the engine PID or container ID and the effective read timeout, then change only `GATEWAY_TIMEOUTS__READ` and repeat startup. Inspect the active gateway snapshot for the new timeout. Verify the engine identity is unchanged and `make smoke-stream` receives a complete reply. Restore the original setting and relaunch.
