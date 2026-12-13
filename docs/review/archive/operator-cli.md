# Standardize operator commands under gateway

Branch `feat/unified-operator-cli` combines operator command standardization and Makefile organization. Preserve the existing CLI, deployment approval checks and named Make targets.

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

The [CLI](../../../src/inference_gateway/cli/main.py) already provides accounts, keys, usage and the HTTPS console. The [project entry point](../../../pyproject.toml) already installs the executable. Document one-time checkout setup with `uv sync --locked` and shell activation with `source .venv/bin/activate`. Keep `uv run --locked gateway …` supported without activation. System-wide installation is a separate packaging decision.

Keep `make console-local` and `make console-cert` as convenient private-development workflows. Keep macOS trust changes explicit with `make console-trust` and `make console-untrust`. Verify `make console` continues to require site-provided TLS files.

## CLI and Makefile ownership

- Keep the installed `gateway` entry point small. Register startup and smoke, access administration, and console and recovery commands by group. Use argparse and shared Python operations. Keep direct script callers and the approved console launch path working.
- Keep shared runner variables and generated help in the root Makefile. Bare `make` and `make help` show documented targets without starting a service. Include `make/gateway.mk`, `console.mk`, `development.mk` and `release.mk`. Preserve the Apple verification shortcut, developer builds, docs and tests.
- Package every required Make include and verify a release with a prebuilt UI and no frontend sources. Exercise both entry points with temporary state, including non-default configuration, secret handling and failures.
- Document the convention in `make/README.md`, the CLI and operations guides, operator how-tos and repository automation skill. Update the roadmap, README, repository map and review record.
- Defer stop, restart, status, model management, additional hardware commands and system-wide installation to their own workflows. Do not expose placeholders.

## Implementation and verification

1. **Share the existing workflows.** Move reusable [startup](../../../src/inference_gateway/operations/startup.py) and [streaming smoke](../../../src/inference_gateway/operations/smoke.py) logic into the installed package. Route the CLI and existing [Make targets](../../../Makefile) through the same implementations. Preserve guided selection, non-interactive operation, timeout and interrupt behavior, readiness, recovery and exit codes. Verify the same arguments and outcomes through both interfaces using disposable fixtures.
2. **Resolve configuration consistently.** Honor the global `--root` option across commands. Preserve flag, process environment, local file and YAML precedence. Keep smoke independent of incomplete draft deployment settings. Test from another working directory, with a non-default gateway port, and with missing credentials. Confirm a failed command leaves existing services and caches untouched.
3. **Make commands discoverable.** Add concise descriptions, argument names, examples and actionable validation errors to top-level and nested help. Verify help works without hardware, credentials or a running server. Keep current account, key and console flags compatible.
4. **Preserve automation.** Support explicit `--json` on account and key listings, key inspection and usage. Preserve existing JSON shapes and scripted defaults. Send diagnostics to stderr. Keep successful key issuance and rotation stdout limited to the one-time secret. Test redirected output, parse JSON and check that listings, help and errors never reveal secrets.
5. **Verify and document.** Run CLI subprocess tests and the Python suite. Exercise complete, interrupted and timed-out streams against a simulated backend. Track real Apple and NVIDIA startup and streaming separately with hardware, model revision, runtime and workload. Refresh the repository map after path changes. Update the [README](../../../README.md) examples and record results and open checks in `docs/review/` for acceptance.

The [CLI guide](../../how-to/use-the-cli.md) covers setup and command selection. The handbook covers [operator commands](../../handbook/operations/startup.md#operator-commands), [key issuance](../../handbook/operations/access.md#first-key) and [stream verification](../../handbook/operations/gateway-api.md#call-the-authenticated-gateway).

## Deferred

Evaluate Typer, Rich and interactive tables separately if the existing parser becomes limiting. Add lifecycle, model, hardware and benchmark commands as their capabilities ship. Keep compatibility wrappers until callers have migrated.

## Review results

Accepted on 2026-12-13. Existing named Make targets remain available. Running bare `make` now prints help. The [Make modules](../../../make/README.md) describe target ownership.

- Clean checkouts passed all 80 tests on both Python 3.10 and 3.13. Ruff, skill alignment, the lockfile check and the repository map check passed.
- Staged a customer bundle with a compiled console, verified the manifest, installed the package non-editably from the local uv cache and exercised both help commands. Canceling first-run Apple selection left the active deployment alone.
- On Apple M4 with vLLM Metal 0.34.0 and vLLM 0.34.0+cpu, a temporary gateway and key used the running engine for `mlx-community/Qwen3-0.6B-4bit` at revision `73e3e38d981303bc594367cd910ea6eb48349da8`. Both `gateway smoke` and `make smoke-stream` passed, each streaming a count to five with a 64-token output limit.
- Still open for hardware verification are a cold Apple launch, NVIDIA startup and streaming, and installation on an isolated customer host. The cached installation used the development machine.
