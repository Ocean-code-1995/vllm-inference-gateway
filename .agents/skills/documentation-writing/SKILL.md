---
name: documentation-writing
description: Write gateway guides and references, including stable handbook documentation for accepted features.
---

# Documentation writing

Choose the format from the reader’s question. An explanation follows one concrete example, such as a streamed request from admission to its final token. A reference records a setting’s owner, units, accepted values, and verified default. A how-to gives prerequisites, commands, observable success, and recovery steps where relevant.

Check implementation claims against current code and configuration. Mark examples from the roadmap as planned. For deployment or benchmark results, identify the model revision, hardware, software versions, and workload that produced them.

Keep narrow edits narrow. Link to the authoritative source using paths relative to the document. For an editable architecture illustration, use [excalidraw-diagram](../excalidraw-diagram/SKILL.md). Check local links and examples before delivery and identify any command that still needs a hardware run.

When a reviewed plan is accepted, update the existing page under `docs/handbook/` that answers the reader’s question. Create a topic page and link it from the [documentation index](../../../docs/index.md) when the outcome introduces a new topic. Describe current behavior, how to use it, and any verified limits. Keep implementation history and acceptance evidence in the review record.

## Operator and consumer workflows

During feature review, ask what an operator or API consumer can now do or must do differently. Check the [task index](../../../docs/how-to/README.md) and [getting started guide](../../../docs/how-to/getting-started.md) before choosing a guide.

- **Update** the existing guide when a task changes, including prerequisites, commands, UI steps, expected results or recovery instructions.
- **Create** a short Markdown guide under `docs/how-to/` when a distinct task needs its own walkthrough and no existing guide covers it. Add it to the task index.
- **Skip** guide edits when the workflow is unchanged, as with an internal package move that preserves documented commands and URLs.

Use a task title, prerequisites, ordered commands or UI actions, an observable success check and recovery advice. Link the guide and the relevant handbook section in both directions. Keep the task index current and update getting started if the first run changes.

During review, run safe examples with disposable state, check links and confirm names against the actual CLI and UI. Keep secrets out of examples and test output. Record simulated checks separately from hardware verification. Update affected commands when changing developer tooling or launcher entry points.

## Root README and roadmap

Review the [root README](../../../README.md) when a change affects what a visitor can run, how a client connects, deployment targets, public architecture or verification status. Keep the introduction, first-run steps, SDK example and test commands consistent with the task guides. Link to the authoritative handbook for details. Internal changes with no reader impact can leave the overview unchanged.

Keep future work and illustrative performance targets in the [roadmap](../../../docs/roadmap.md). When a feature ships, update the roadmap and describe what is available separately from what has been verified on each target. Link to evidence for serving or performance claims.

For user-visible changes, review the screenshots under `docs/assets/screenshots/`. Capture the built UI with disposable data and inspect the whole frame for secrets, live links and identifying information. Provide descriptive alt text. Check local links, render changed diagrams, verify workflow badge paths and exercise changed examples where possible.

## Package READMEs

Create a `README.md` for each new substantial package under `src/inference_gateway/`. A package merits a guide when it owns a distinct responsibility or developers need a map of several entry points. Cover small helpers and schema directories in the parent guide. Update the parent map and affected guides when ownership, imports, entry points or behavior change.

Use the [gateway package guide](../../../src/inference_gateway/README.md) as the starting point. Aim for 40–100 lines when useful. Keep simple guides shorter.

1. **Overview** — Name the package and explain who uses it in the opening paragraph.
2. **Responsibilities** — Explain what belongs here and what neighboring packages own.
3. **Architecture** — Identify callers, dependencies and important boundaries. Use a short Mermaid diagram when it clarifies a flow.
4. **File structure** — Link directly to the entry point, key files and child guides. Explain where to make a change.
5. **Example flow** — Trace one real request, command or failure through named functions.
6. **Related documentation** — Link to the parent guide, relevant handbook, how-to or focused tests. Keep procedures and configuration details in their authoritative guides.

Check the flow against source and tests, resolve relative links from the guide, and verify any diagrams. Run `make docs-structure` when paths change and include the updated repository map.
