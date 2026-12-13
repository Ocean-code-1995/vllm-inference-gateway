# Use the gateway CLI

Use the operator account on the deployment host. From a checkout with uv and Python 3.10 or later, install the locked environment once and activate it in the current terminal.

```sh
uv sync --locked
source .venv/bin/activate
command -v gateway
gateway --help
```

The executable should be in this checkout's `.venv/bin/`. Help lists the commands without opening a store, downloading weights or starting a service. In a new terminal, repeat the activation. To skip activation, run `uv run --locked gateway --help` or use `.venv/bin/gateway` directly. For a managed offline release, use its [installed environment](customer-installation.md).

## Choose an operation

| Task | Command |
| --- | --- |
| Start interactively | `gateway start` |
| Start an existing profile without prompts | `gateway start --target apple --profile local --non-interactive` |
| Check a stream | `gateway smoke` |
| Inspect grants | `gateway accounts list --json` and `gateway keys list --json` |
| Inspect one credential | `gateway keys inspect "$KEY_ID" --json` |
| Read daily charges or audit events | `gateway usage --json` or `gateway audit` |
| Check TLS and recovery options | `gateway console --help`, `gateway backup --help`, `gateway restore --help` |

Use `gateway keys --help` to see the actions and `gateway keys issue --help` for one action. Keep shell tracing off during [key issuance](create-an-api-key.md#use-the-cli). Issuance and rotation print only the new secret unless you specify `--secret-file`. Rotation leaves the old key active until you [revoke it](manage-api-keys.md#revoke-a-key).

## Select the installation

Run commands from the installation root by default. From another working directory, put `--root` before the command. For example, after activation on a customer host, use `gateway --root /opt/inference/current usage --json`. This selects the configuration and state, and resolves relative certificate, secret-file and recovery paths under that directory. Absolute paths remain absolute.

## Check the running service

[Start the gateway](start-the-gateway.md) and export a key with `models:read` and `inference:generate` for the deployed model. Run `gateway smoke`. Expect multiple content chunks and a final **PASS**. The check consumes tokens. If discovery fails, verify the local port, the model's readiness and both grants. See [troubleshooting](troubleshoot-startup.md).

If the shell cannot find `gateway`, check the installation directory and reactivate its environment. Run `make help` for [developer targets and compatible shortcuts](../../make/README.md). See the [startup handbook](../handbook/operations/startup.md#operator-commands) for command behavior.
