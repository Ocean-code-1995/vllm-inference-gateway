# Start the gateway with a saved model

Use this when the host already has a valid profile. Issue an active key before the smoke test. For a fresh checkout, follow [Getting started](getting-started.md).

On Apple Silicon, use `make start TARGET=apple`. For Chat on the gateway's own listener, run `make console-build` before first launch. To manage keys separately, use [`make console-local`](start-the-console.md) in another terminal.

1. From the repository root, start with the saved settings and automatic target selection.

   ```sh
   make start
   ```

2. Check the printed target, model and profile. Press Enter to start. When **Ready** appears, press Ctrl-C to leave log following without stopping inference.
3. In a shell with `GATEWAY_API_KEY` set, run `make smoke-stream`. A successful stream ends with **PASS**.

For unattended startup with a configured profile, use `make start NON_INTERACTIVE=1`. It returns after readiness. Add `TARGET=nvidia` or `TARGET=apple` to select the host runtime explicitly. Set `PROFILE` to a saved filename without its extension if needed.

If configuration or preflight fails, [troubleshoot startup](troubleshoot-startup.md). See [launcher settings](../handbook/operations/startup.md#configure-the-gateway) for overrides and restart behavior.
