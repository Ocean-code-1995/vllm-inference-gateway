# Plan for the runtime lifecycle interface

Proposed branch — `refactor/runtime-lifecycle`. The operator keeps using `make start`, existing profiles, and the same loopback endpoint. The observable goal is that a cold launch, cached restart, or repeated start of an already healthy service behaves the same after extraction.

## Implementation

1. Trace the existing [launcher](../../../scripts/start.py), [serving implementation](../../../src/inference_gateway/operations/serving.py), and [startup tests](../../../tests/test_startup.py). Capture which operations occur before weight download, which require confirmation, and when the last-good profile is promoted.
2. Introduce a small Python `Runtime` protocol in an importable runtime package. Let `preflight` verify target prerequisites, `ensure_started` start or reuse the selected deployment and return an owned service handle, and `status` report starting, running or exited. The handle should carry what the coordinator needs to probe readiness and point the operator to logs.
3. Implement `AppleMetalRuntime` with the pinned interpreter and launchd job, and `NvidiaDockerRuntime` with the CUDA probe and Compose service. Select the implementation once in the launcher. Keep target-specific config translation with its runtime and keep profile selection, locking, cache preparation, readiness deadlines and recovery state shared.
4. Preserve launchd label derivation, Compose project identity, cache paths, service binding and existing recovery files across the refactor. Newly moved modules must resolve the same repository root. A repeated start with unchanged configuration should reuse the healthy process. On failure, identify the owned service and preserve the last successful profile.

## Verification and rollback

| Check | Passing evidence |
| --- | --- |
| Coordinator tests | A fake runtime moves from starting to running before health succeeds. An exited service and a deadline expiry return a failure and leave recovery state intact. |
| Target contracts | Disposable fixtures confirm the expected Compose arguments and config mounts, plus launchd first-spawn handling and reuse of the gateway-owned job. |
| Existing operator path | Run `make test`. On the M4 run `make start`, `make smoke-stream`, then an actual service restart with Hub access disabled. Verify the served alias, a new process after restart, and a complete stream. |
| NVIDIA evidence | Validate Compose locally. Use a CUDA host to verify GPU visibility, readiness, and inference before claiming hardware acceptance. |

Revert the refactor if the same deployment can no longer be discovered or its cached profile reused. Cache migration, new HTTP endpoints, and UI work belong outside this branch.
