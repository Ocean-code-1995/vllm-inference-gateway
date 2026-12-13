# Management API and console

Start at [app.py](app.py) to see how the HTTPS server is assembled. Start at [operator.py](operator.py) to see how the four operator route groups are registered.

## Responsibilities

The console serves the React pages, authenticates operators and provides administration endpoints. It also hosts the isolated recipient application and a limited relay for Model Test Chat.

## Architecture

```mermaid
flowchart TD
    Server[serve] --> Console[console]
    Console -->|/console| UI[React pages]
    Console -->|/manage| Operator[operator_app]
    Console -->|/collect| Recipient[recipient_app]
    Console --> Relay[chat_routes]
    Operator --> Login[Local login]
    Operator --> Guard[Protected router]
    Guard --> Logout[Logout]
    Guard --> Credentials
    Guard --> Deployments
    Guard --> Monitoring
```

Managed installations also register the OpenID Connect login flow at `/manage/oidc`. When configured, a separate recipient hostname routes to a collection-only application.

## File structure

| File | Responsibility |
| --- | --- |
| [app.py](app.py) | Bind the HTTPS listener, assemble applications and probe the gateway |
| [operator.py](operator.py) | Build the `/manage` application, register routes and translate common failures |
| [auth.py](auth.py) | Operator cookies, sign-in callbacks, session expiry and browser write checks |
| [routes/](routes/README.md) | Map operator endpoints to handlers and role checks |
| [relay.py](relay.py) | Forward supported inference requests and streaming responses |

## Example flow

1. The [CLI](../../cli/README.md) starts `serve`. The local listener binds before the launch credential is displayed.
2. The operator signs in. The server issues a session cookie scoped to `/manage`.
3. The console loads `/manage/inventory` and obtains a CSRF token for writes.
4. An authorized operator can now prepare an invitation through the credentials routes.

## Related documentation

[API overview](../README.md) · [Start the console](../../../../docs/how-to/start-the-console.md) · [Access tests](../../../../tests/test_access.py)
