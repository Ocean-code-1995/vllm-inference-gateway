# Start the gateway with a saved model

Use this when the host already has a valid profile. [Activate the operator CLI](use-the-cli.md) from the installation root. For a fresh checkout, follow [Getting started](getting-started.md).

1. Run `gateway start` for automatic selection, `gateway start --target apple` on Apple Silicon or `gateway start --target nvidia` on a Linux GPU host.
2. Check the printed target, model and profile. Press Enter to start. When **Ready** appears, press Ctrl-C to leave log following without stopping inference.
3. With `GATEWAY_API_KEY` exported for a key that can discover and generate on that model, run `gateway smoke`. A successful stream ends with **PASS**.

For unattended startup, use `gateway start --profile production --non-interactive` with an existing `production.yaml`. The process returns after readiness. Add `--timeout 1200` for a 20-minute readiness deadline.

For Chat on the gateway's own listener, build the UI with `make console-build` before launch. To manage keys separately, use [the operator console](start-the-console.md). Existing `make start TARGET=apple` and `make smoke-stream` shortcuts still work.

If configuration or preflight fails, [troubleshoot startup](troubleshoot-startup.md). See [launcher settings](../handbook/operations/startup.md#configure-the-gateway) for overrides and restart behavior.
