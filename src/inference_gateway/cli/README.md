# Operator CLI

The [project script declaration](../../../pyproject.toml) installs `gateway`. Start at [main.py](main.py) to follow argument parsing, installation selection and dispatch.

## Responsibilities

The CLI presents commands and translates arguments and failures into terminal output. The access, configuration and operations packages own the underlying policies. Help works before a model or credential exists.

## Architecture

Each command module registers subcommands with argparse and binds handlers. The selected handler receives a resolved installation root. The [Make shortcuts](../../../make/README.md) invoke the installed CLI. The legacy scripts supply their checkout as the default root.

## File structure

| Module | Commands and dependencies |
| --- | --- |
| [serving.py](serving.py) | `start` and `smoke` use [startup](../operations/startup.py) and the [stream check](../operations/smoke.py) |
| [credentials.py](credentials.py) | `accounts` and `keys` call [credential operations](../access/credentials.py) |
| [administration.py](administration.py) | `console` starts the [HTTPS server](../api/management/app.py), `usage` and `audit` read reports, `backup` and `restore` invoke [recovery](../operations/recovery.py) |

## Example flow

1. `gateway start --target apple` resolves CLI flags, environment, local settings and shared policy.
2. The startup operation selects the runtime, confirms the profile and prepares the checkpoint.
3. The serving coordinator checks readiness before promoting the profile.
4. `gateway smoke` independently reads the loopback connection and tests streaming with an application key.

## Related documentation

[Package overview](../README.md) · [Use the CLI](../../../docs/how-to/use-the-cli.md) · [Compatibility tests](../../../tests/test_operator_cli.py)
