---
name: repo-architecture
description: Choose component ownership and review cross-component contracts in the gateway, serving runtime, deployment configuration, and benchmarks.
---

# Repository architecture

Start with the [package architecture](../../../src/inference_gateway/README.md) and inspect the implementation that exists. Follow a request from the public endpoint through the serving runtime and back to the client before moving responsibilities between components.

Keep client-facing contracts such as authentication, error responses, streaming, and cancellation at the gateway boundary. Keep model startup, readiness, and shutdown with the runtime. Put container and hardware configuration with the deployment that consumes it. Let one component own each configuration value and make the handoff explicit.

Test at the boundary affected by the change. For streaming, check what the client receives and whether disconnects reach upstream. For performance claims, measure the public endpoint and use engine metrics to diagnose the result. Add interfaces when they isolate a real dependency or preserve a supported contract.

When creating a substantial package or changing component ownership, follow the [package README convention](../documentation-writing/SKILL.md#package-readmes). If public interfaces or deployment boundaries change, update the [root architecture diagram](../../../README.md#architecture). Review the parent map, the affected package guides and the repository ownership table together. Trace the documented example across the actual entry points and check that dependencies agree with the architecture tests.
