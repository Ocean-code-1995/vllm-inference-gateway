---
name: repository-automation
description: Create or revise repository scripts, Make targets, hooks, and developer commands for setup, smoke tests, or benchmarks.
---

# Repository automation

Inspect existing entry points and callers before adding a command. Keep deployment and runtime decisions in their owning configuration or service so wrappers and CI exercise the same behavior.

Resolve repository paths from the script location. Pass subprocess arguments as a list, preserve the caller’s environment, and propagate failure status. Keep access tokens out of command output. Give startup and readiness polling a deadline and include the last useful diagnostic when it expires.

Track the resources a run created. On interruption or failure, clean up its containers or processes and preserve shared model caches and independently started services. Make repeated runs safe. Exercise success, timeout, and cleanup paths with disposable fixtures where practical. Label hardware-specific results with the actual machine used.

## Operator commands and Make targets

Register operator commands by group under [cli/](../../../src/inference_gateway/cli/README.md). Keep reusable workflows in the installed package and share them with the console, scripts and Make. Resolve installation state through the global `--root`. Preserve existing exit codes, JSON shapes, one-time secret delivery and help without a running service.

Keep the root [Makefile](../../../Makefile) focused on shared variables, includes and help. Follow the [Make module convention](../../../make/README.md) for target placement and generated descriptions. Plain `make` must only print help. Keep trust changes explicit. Verify CLI and wrapper behavior together, including non-interactive failures and customer bundles that ship a prebuilt console without frontend sources.
