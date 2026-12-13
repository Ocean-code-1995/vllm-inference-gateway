---
name: documentation-writing
description: Write gateway guides and references, including stable handbook documentation for accepted features.
---

# Documentation writing

Choose the format from the reader’s question. An explanation follows one concrete example, such as a streamed request from admission to its final token. A reference records a setting’s owner, units, accepted values, and verified default. A how-to gives prerequisites, commands, observable success, and recovery steps where relevant.

Check implementation claims against current code and configuration. Mark examples from the roadmap as planned. For deployment or benchmark results, identify the model revision, hardware, software versions, and workload that produced them.

Keep narrow edits narrow. Link to the authoritative source using paths relative to the document. For an editable architecture illustration, use [excalidraw-diagram](../excalidraw-diagram/SKILL.md). Check local links and examples before delivery and identify any command that still needs a hardware run.

When a reviewed plan is accepted, update the existing page under `docs/handbook/` that answers the reader’s question. Create a topic page and link it from the [documentation index](../../../docs/index.md) when the outcome introduces a new topic. Describe current behavior, how to use it, and any verified limits. Keep implementation history and acceptance evidence in the review record.

## Operator workflows

When a feature adds or changes an operator task, create or update its short guide under `docs/how-to/`. Check the [task index](../../../docs/how-to/README.md) and [getting started guide](../../../docs/how-to/getting-started.md) for affected steps. Use a task title, prerequisites, ordered commands or UI actions, an observable success check and recovery advice. Link back to the relevant handbook section for details and link the guide from that section. Keep the task index current.

During review, run safe examples with disposable state, check links and confirm names against the actual CLI and UI. Keep secrets out of examples and test output. Record simulated checks separately from hardware verification. Update affected commands when changing developer tooling or launcher entry points.
