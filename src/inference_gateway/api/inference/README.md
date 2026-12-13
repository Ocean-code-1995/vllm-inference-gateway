# Inference API

The customer application sends a bearer key and a public model name to the inference listener. Start at [from_environment](app.py) for deployed startup or `create_app` for tests with an injected upstream client.

## Responsibilities

This package enforces admission limits, validates OpenAI-compatible requests and communicates with the model engine. It also exposes health, readiness, discovery, capabilities and token counting.

## Architecture

The [runtime](../../runtime/README.md) starts the services. The HTTP application reads the resulting configuration, maintains a readiness view and handles requests. [Access](../../access/README.md) supplies effective grants and durable usage accounting.

```mermaid
flowchart LR
    Client --> Admission
    Admission -->|verify key| Policy[Access policy]
    Admission --> Chat[Chat route]
    Chat -->|count and generate| Engine
    Chat -->|reserve| Usage[Usage ledger]
    Engine --> Stream[Response stream]
    Stream --> Client
    Admission -->|settle| Usage
```

## File structure

| File | Where to look |
| --- | --- |
| [app.py](app.py) | Application lifetime, middleware and router registration |
| [auth.py](auth.py) and [admission.py](admission.py) | Bearer parsing, grant enforcement, capacity and settlement |
| [routes/health.py](routes/health.py) and [routes/models.py](routes/models.py) | Liveness, readiness, model discovery and capabilities |
| [schemas/chat.py](schemas/chat.py) and [routes/chat.py](routes/chat.py) | Request validation, prompt counting, output limits and generation |
| [upstream.py](upstream.py) | Engine monitoring, streaming and cleanup |
| [stream_stats.py](stream_stats.py) and [request_diagnostics.py](request_diagnostics.py) | Stream observations and request state |
| [errors.py](errors.py) | Request IDs, safe error responses and completion events |

## Example flow

1. A client submits `POST /v1/chat/completions` with streaming enabled.
2. Admission verifies the key and checks limits. The route validates the model and counts prompt tokens.
3. The route reserves the prompt plus the output ceiling. A budget denial returns HTTP 429 before generation.
4. The stream relays engine events. Admission settles known usage and preserves the reservation when the outcome is uncertain.

## Related documentation

[API overview](../README.md) · [HTTP contract](../../../../docs/handbook/operations/gateway-api.md) · [Gateway tests](../../../../tests/test_gateway.py)
