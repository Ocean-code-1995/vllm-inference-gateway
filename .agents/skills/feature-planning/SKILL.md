---
name: feature-planning
description: Plan, verify, and close out gateway features and deployment changes, including handbook updates after acceptance.
---

# Feature planning

Start with the client or operator outcome. Identify the affected interface, runtime dependencies, and decisions the implementation must settle. Check the [project roadmap](../../../README.md) and current tree to distinguish intended capabilities from existing behavior.

Break work at boundaries that can be verified independently. For a cold-start feature, specify what readiness returns during model loading, what changes once inference is available, and what the client sees when startup fails. Include recovery or rollback when the change affects deployed state.

Pair each acceptance criterion with its evidence. A simulated backend can exercise response framing and disconnect handling. A real model on the target GPU is needed to verify model loading and measure latency. Record unresolved assumptions and the environment needed to resolve them.

## Acceptance and handbook closeout

Start the plan in `docs/todos/`. Include a closeout item identifying the handbook topic the change affects. After implementation and verification, record the evidence and open checks, and move the plan to `docs/review/` for acceptance.

Once the user accepts the reviewed outcome, use [documentation writing](../documentation-writing/SKILL.md) to update the relevant handbook page in the same closeout. Record acceptance and link the exact handbook section in the review record. If the section already describes the outcome accurately, verify and link it. Preserve outstanding work in an active plan before moving the completed record to `docs/review/archive/`.
