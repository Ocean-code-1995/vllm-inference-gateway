# HTTP interfaces

Choose an entry point by who sends the request. The application, administrator and credential recipient each have a different way to authenticate.

## Responsibilities

HTTP handlers parse requests, apply caller checks and translate outcomes into responses. [Access](../access/README.md) owns the underlying grant decisions and accounting. [Identity](../identity/README.md) supplies identity configuration and operator session records.

## Architecture

```mermaid
flowchart TD
    Client[Application] --> I[Inference listener]
    Browser[Operator browser] --> M[HTTPS console listener]
    Recipient[Recipient browser] --> M
    I --> Routes[Inference routes]
    M -->|/manage| Operator[Operator application]
    M -->|/collect| Claim[Recipient application]
    M -->|Test Chat| Relay[Chat relay]
    Relay --> I
```

The relay forwards selected inference requests to the local listener. A separate collection hostname can expose just the recipient application. The [ingress example](../../../deploy/ingress.conf) shows the customer-facing hostnames.

## File structure

| Package | Entry point | Start here for |
| --- | --- | --- |
| [Inference](inference/README.md) | [create_app](inference/app.py) | Bearer keys, model discovery, counting, chat and health |
| [Management](management/README.md) | [console](management/app.py) | Operator login, administration, the browser UI and relay |
| [Collection](collection/README.md) | [recipient_app](collection/app.py) | Link preview, recipient identity and explicit claim |

## Example flow

1. An operator requests an invitation through `POST /manage/invite`.
2. The recipient opens `/collect/` and previews the invitation. Only a successful claim creates a key.
3. A client presents the key to `GET /v1/models`. The inference listener filters discovery by the key and account permissions.

## Related documentation

[Package overview](../README.md) · [API contract](../../../docs/handbook/operations/gateway-api.md) · [Security layers](../../../docs/handbook/operations/security-layers.md)
