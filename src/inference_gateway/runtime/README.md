# Serving runtime

[select_runtime](__init__.py) chooses the service implementation for the host. Apple Silicon uses native Metal services managed by launchd. Linux with NVIDIA hardware uses Docker Compose.

## Responsibilities

Runtime adapters check prerequisites, start or reuse services and report process state. The [startup coordinator](../../../scripts/serving.py) follows startup through readiness. A running process can still be loading its model.

## Architecture

The [launcher](../../../scripts/start.py) combines [host settings](../config/README.md) with a validated [model profile](../profiles/README.md). Both adapters implement the same lifecycle contract. The [inference API](../api/inference/README.md) communicates with the engine after launch.

## File structure

| File | Responsibility |
| --- | --- |
| [__init__.py](__init__.py) | Select a target compatible with the host |
| [contract.py](contract.py) | Define runtime operations, service handles and engine configuration |
| [checkpoints.py](checkpoints.py) | Inspect cached files, preview downloads and prepare a pinned snapshot |
| [apple.py](apple.py) | Select the Metal interpreter and manage launchd jobs |
| [nvidia.py](nvidia.py) | Coordinate NVIDIA containers using [Compose](../../../compose.yaml) |
| [gateway.py](gateway.py) | Prepare the gateway configuration and private upstream credential |
| [engine_guard.py](engine_guard.py) | Check the private credential at the engine boundary |

## Example flow

1. An Apple launch selects `AppleMetalRuntime` after checking the host and reserved port.
2. The launcher prepares the checkpoint and calls `ensure_started`.
3. The adapter calculates a gateway revision from inference code, shared dependencies and console availability.
4. A changed access policy module changes that revision. Editing the terminal renderer alone leaves it unchanged.
5. The coordinator checks service state and readiness before treating the launch as successful.

## Related documentation

[Package overview](../README.md) · [Startup handbook](../../../docs/handbook/operations/startup.md) · [Runtime tests](../../../tests/test_startup.py)
