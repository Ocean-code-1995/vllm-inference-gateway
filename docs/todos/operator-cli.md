# Standardize operator commands under gateway

**Planned follow-up.** Start on a new branch from updated main after `feat/scoped-inference-access` merges. Keep implementation out of the access feature. Recheck the merged commands before changing them.

An operator should be able to discover and run every supported operation through `gateway --help`. Make remains the contributor interface for tests, console builds, development and documentation. uv manages the Python environment and provides a convenient runner for automation.

## Command contract

| Current invocation | Preferred invocation after this change |
| --- | --- |
| `make start` | `gateway start` |
| `make start TARGET=nvidia PROFILE=coding NON_INTERACTIVE=1` | `gateway start --target nvidia --profile coding --non-interactive` |
| `make smoke-stream` | `gateway smoke` |
| `make key-issue` | `gateway keys issue` |
| `make key-revoke KEY_ID="$KEY_ID"` | `gateway keys revoke "$KEY_ID"` |
| `uv run --locked gateway …` | `gateway …` in the activated environment |

The [CLI](../../src/inference_gateway/cli/main.py) already provides accounts, keys, usage and the HTTPS console. The [project entry point](../../pyproject.toml) already installs the executable. Document one-time checkout setup with `uv sync --locked` and shell activation with `source .venv/bin/activate`. Keep `uv run --locked gateway …` supported without activation. System-wide installation is a separate packaging decision.

Keep `make console-local` and `make console-cert` as convenient private-development workflows. Keep macOS trust changes explicit with `make console-trust` and `make console-untrust`. Verify `make console` continues to require site-provided TLS files.

## Implementation and verification

1. **Share the existing workflows.** Move reusable [startup](../../scripts/start.py) and [streaming smoke](../../scripts/smoke_stream.py) logic into the installed package. Route the CLI and existing [Make targets](../../Makefile) through the same implementations. Preserve guided selection, non-interactive operation, timeout and interrupt behavior, readiness, recovery and exit codes. Verify the same arguments and outcomes through both interfaces using disposable fixtures.
2. **Resolve configuration consistently.** Honor the global `--root` option across commands. Preserve flag, process environment, local file and YAML precedence. Keep smoke independent of incomplete draft deployment settings. Test from another working directory, with a non-default gateway port, and with missing credentials. Confirm a failed command leaves existing services and caches untouched.
3. **Make commands discoverable.** Add concise descriptions, argument names, examples and actionable validation errors to top-level and nested help. Verify help works without hardware, credentials or a running server. Keep current account, key and console flags compatible.
4. **Preserve automation.** Support explicit `--json` on account and key listings, key inspection and usage. Preserve existing JSON shapes and scripted defaults. Send diagnostics to stderr. Keep successful key issuance and rotation stdout limited to the one-time secret. Test redirected output, parse JSON and check that listings, help and errors never reveal secrets.
5. **Verify and document.** Run CLI subprocess tests and the Python suite. Exercise complete, interrupted and timed-out streams against a simulated backend. Track real Apple and NVIDIA startup and streaming separately with hardware, model revision, runtime and workload. Refresh the repository map after path changes. Update the [README](../../README.md) examples and record results and open checks in `docs/review/` for acceptance.

On acceptance, update the [startup](../handbook/operations/startup.md), [access](../handbook/operations/access.md) and [API](../handbook/operations/gateway-api.md) guides. Link the exact sections in the review record before archiving it.

## Deferred

Evaluate Typer, Rich and interactive tables separately if the existing parser becomes limiting. Add lifecycle, model, hardware and benchmark commands as their capabilities ship. Keep compatibility wrappers until callers have migrated.
