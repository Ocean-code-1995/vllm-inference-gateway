# Administrator CLI

The installed `gateway` command runs local administration tasks against an installation. Start at [main](main.py) to follow argument parsing and command dispatch.

## Responsibilities

The CLI translates terminal arguments into typed account and key changes, prints reports, starts the HTTPS console and invokes offline recovery. The [project script declaration](../../../pyproject.toml) connects `gateway` to `inference_gateway.cli.main:main`.

## Architecture

Local commands use the installation selected by `--root` and call Python functions directly. The console command starts a long-running listener. The other command groups can run independently of the browser UI.

## File structure

| Command group in [main.py](main.py) | Implementation |
| --- | --- |
| `accounts`, `keys` | [Credential operations](../access/credentials.py) |
| `usage` | [Usage reports](../access/usage.py) |
| `audit` | [Access event history](../access/store.py) |
| `backup`, `restore` | [Offline recovery](../operations/recovery.py) |
| `console` | [HTTPS server](../api/management/app.py) |

## Example flow

1. `uv run gateway keys list` selects the installation and resolves its credential directory.
2. [host_actor](../identity/sessions.py) identifies the local operating-system user.
3. `manage` reads the inventory. The CLI selects the key records and prints JSON.

To inspect available arguments without reading installation state, run `uv run gateway keys --help`.

## Related documentation

[Package overview](../README.md) · [Manage keys](../../../docs/how-to/manage-api-keys.md) · [Start the console](../../../docs/how-to/start-the-console.md)
