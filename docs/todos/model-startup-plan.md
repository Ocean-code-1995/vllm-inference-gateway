# Remaining startup work and hardware verification

Guided and unattended startup, profile selection, checkpoint caching, readiness and recovery profiles are implemented. The [startup handbook](../handbook/operations/startup.md) describes the operator workflow. Apple text inference, streaming and cached restart have been exercised on an M4.

## Failure diagnostics

On startup timeout or process exit, include the affected model and recent sanitized diagnostics alongside the existing log inspection command. Verify this in unattended mode, including the case where logs are unavailable.

## Hardware acceptance

- **NVIDIA remains open.** Use the [live NVIDIA test](live-nvidia-console.md) for cold and cached startup, service recovery, streaming, concurrency and log verification.
- **Vision remains open.** Follow the [live image test](live-vision.md) for each target advertised for vision.
- **Apple startup evidence.** Record cold-start timing with a disposable empty cache alongside the cached-run evidence, macOS version, chip, memory, model revision and runtime version.
