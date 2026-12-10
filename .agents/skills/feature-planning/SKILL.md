---
name: feature-planning
description: Plan a substantial gateway feature or deployment change with observable acceptance criteria and an executable verification path.
---

# Feature planning

Start with the client or operator outcome. Identify the affected interface, runtime dependencies, and decisions the implementation must settle. Check the [project roadmap](../../../README.md) and current tree to distinguish intended capabilities from existing behavior.

Break work at boundaries that can be verified independently. For a cold-start feature, specify what readiness returns during model loading, what changes once inference is available, and what the client sees when startup fails. Include recovery or rollback when the change affects deployed state.

Pair each acceptance criterion with its evidence. A simulated backend can exercise response framing and disconnect handling. A real model on the target GPU is needed to verify model loading and measure latency. Record unresolved assumptions and the environment needed to resolve them.
