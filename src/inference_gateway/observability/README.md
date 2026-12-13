# Observability

This package turns gateway events into structured JSON and renders those records for an operator watching the terminal.

## Responsibilities

The event writer limits the fields included in diagnostic records. The terminal renderer formats those fields for people. [Access](../access/README.md) separately stores credential audit history and token charges.

## Architecture

[Inference middleware](../api/inference/errors.py) observes request outcomes and [engine monitoring](../api/inference/upstream.py) reports readiness. Both use the same event writer. The terminal reader consumes a line of text without importing HTTP handlers.

## File structure

| Entry point | Responsibility |
| --- | --- |
| [configure_events](events.py) | Configure the dedicated gateway logger |
| [emit](events.py) | Add timestamp, severity and event name, then include allowed scalar fields |
| [render](terminal.py) | Format a gateway record, optionally color it and pass unrelated lines through unchanged |

## Example flow

1. A chat request receives a request ID. [RequestDiagnostics](../api/inference/request_diagnostics.py) collects observations during processing.
2. At completion the middleware supplies the request ID, status and available timing data to `emit`.
3. The writer filters fields using `FIELDS`. Request bodies and authorization headers are outside that set.
4. The launcher can render the same JSON record as a readable terminal line.

When adding a field, check the producing code and the shared allowlist. Keep values safe even when the field name is allowed.

## Related documentation

[Package overview](../README.md) · [Gateway API](../../../docs/handbook/operations/gateway-api.md) · [Gateway tests](../../../tests/test_gateway.py)
