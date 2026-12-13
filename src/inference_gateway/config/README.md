# Configuration

The launcher needs a target, a profile selection and gateway limits. A client checking status only needs the gateway address. [loader.py](loader.py) provides a separate entry point for each case.

## Responsibilities

This package reads host settings and validates shared gateway policy. [Profiles](../profiles/README.md) handles checkpoint settings. The [runtime](../runtime/README.md) passes the resolved configuration to the services it starts.

## Architecture

`load_settings` reads the [shared YAML](../../../config/gateway.yaml) and applies supported overrides from the local `.env` file, process environment and explicit launcher arguments, in that order. Later supplied values take precedence. `load_connection` resolves the loopback port independently.

## File structure

| File | Responsibility |
| --- | --- |
| [loader.py](loader.py) | Resolve input sources and report invalid settings by field |
| [launcher.py](launcher.py) | Define host settings and the gateway connection |
| [gateway.py](gateway.py) | Validate gateway settings, timeouts and admission limits |
| [yaml_loader.py](yaml_loader.py) | Read YAML mappings and reject duplicate keys |

## Example flow

1. An operator sets `GATEWAY_PORT` in the local environment file.
2. If the shell exports a different nonempty port, both loaders prefer the shell value.
3. The launcher validates the deployment settings before model lookup.
4. The [console relay](../api/management/relay.py) uses `load_connection` to reach the selected port.

## Related documentation

[Package overview](../README.md) · [Configure the gateway](../../../docs/handbook/operations/startup.md#configure-the-gateway) · [Configuration tests](../../../tests/test_configuration.py)
