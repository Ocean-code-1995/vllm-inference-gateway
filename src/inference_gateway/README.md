# Inference Gateway packages

Start here to follow a request from a customer application to a local model, or to find the code behind an operator action.

## Responsibilities

The gateway exposes a model under a public name, controls which applications can use it and records token consumption. The launcher prepares the model and starts the services. The [React UI](../../ui/src/) calls the HTTP interfaces.

## Architecture

The arrows show which component calls the next one. The console and recipient page share an HTTPS listener. The inference listener runs separately.

```mermaid
flowchart LR
    Client[Customer application] --> Inference[Inference API]
    Console[Operator console] --> Management[Management API]
    Recipient[Recipient page] --> Collection[Collection API]
    Management --> Access
    Collection --> Access
    Inference --> Access
    Inference --> Engine[Model engine]
    CLI --> Access
    CLI --> Operations
    Management --> Operations
    Operations --> Launcher
    Launcher --> Runtime
    Runtime -->|starts| Engine
```

## File structure

| Start here | For changes to |
| --- | --- |
| [API](api/README.md) | HTTP entry points and routing by audience |
| [Access](access/README.md) | Service accounts, credentials, permissions, audit and token budgets |
| [Identity](identity/README.md) | Operator sessions and trusted identity provider settings |
| [CLI](cli/README.md) | Local administrator commands |
| [Operations](operations/README.md) | Approved deployment jobs, backup and recovery |
| [Config](config/README.md) | Host settings and gateway policy |
| [Profiles](profiles/README.md) | Model selection, public names and hardware-specific settings |
| [Runtime](runtime/README.md) | Checkpoint preparation and service lifecycle |
| [Observability](observability/README.md) | Structured events and terminal rendering |
| [persistence.py](persistence.py) | Atomic file writes shared by launcher and recovery code |

## Example flow

1. An administrator approves an application and creates a link in [management](api/management/README.md).
2. The recipient uses [collection](api/collection/README.md) to issue the key once.
3. The application sends a chat request to [inference](api/inference/README.md).
4. Access checks the live grants. Inference reserves tokens, calls the model and records the outcome.

## Related documentation

[Repository map](../../docs/handbook/development/repository-structure.md) · [Customer workflow](../../docs/handbook/operations/customer-workflow.md) · [Import boundary tests](../../tests/test_architecture.py)
