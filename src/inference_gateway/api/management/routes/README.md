# Operator route map

[operator_app](../operator.py) assembles the routes mounted at `/manage`. Each module exposes a `register` function. Paths below include the mount prefix.

## Responsibilities

Handlers translate browser requests into access, deployment or monitoring operations. Each handler applies the role checks for its operation.

## Architecture

The local login handler attaches directly to the operator application. It checks the origin and request format before accepting the launch credential. The other routes below use a shared router protected by [OperatorGuard.authorize](../auth.py).

For protected writes the guard checks the session, origin, JSON content type, size and CSRF token. It checks the session again after reading the body. The separate [federated login flow](../auth.py) has its own callback.

## File structure

| Handler | Endpoints under `/manage` | Purpose |
| --- | --- | --- |
| [sessions.py](sessions.py) | `POST /login`, `POST /logout` | Establish or remove a local session |
| [credentials.py](credentials.py) | `GET /inventory` | Return grants, invitation states, usage and session details |
| [credentials.py](credentials.py) | `POST /invite`, `POST /cancel`, `POST /change` | Prepare or cancel handovers and change accounts or keys |
| [deployments.py](deployments.py) | `GET /deployments`, `POST /deployments` | Inspect approved profiles or start a platform operation |
| [monitoring.py](monitoring.py) | `GET /model`, `GET /status`, `GET /settings`, `GET /audit` | Check readiness, policy and permitted audit history |
| [__init__.py](__init__.py) | Shared headers | Keep sensitive responses out of caches |

## Example flow

1. The browser sends a confirmed profile selection to `POST /manage/deployments`.
2. The shared guard validates the request. The handler requires the platform role.
3. [Deployments.start](../../../operations/deployments.py) checks the selection and starts the job.
4. The browser reads the journal through `GET /manage/deployments`.

## Related documentation

[Management application](../README.md) · [Customer workflow](../../../../../docs/handbook/operations/customer-workflow.md) · [Customer tests](../../../../../tests/test_customer.py)
