# Identity

This package describes who signed in. It provides trusted OpenID Connect (OIDC) settings, operator role mapping and the local identity used for host administration.

## Responsibilities

An operator has a role such as `platform`, `access` or `auditor`. An application has a service account and scoped key. [Access](../access/README.md) owns those application permissions.

## Architecture

The management and collection applications share provider settings and create separate OIDC clients. Each application owns its HTTP callbacks and cookies. Only the operator flow maps group membership to an administrator or auditor role.

## File structure

| File | Responsibility |
| --- | --- |
| [provider.py](provider.py) | Validate site configuration, create OIDC clients and map verified claims to one operator role |
| [sessions.py](sessions.py) | Define the operator session record and identify the effective local user |
| [Management authentication](../api/management/auth.py) | Run the login flow, rotate cookies and reject expired operator sessions |
| [Collection routes](../api/collection/routes.py) | Bind a recipient to the verified issuer and subject |

## Example flow

1. `configured_provider` reads the site file selected by `GATEWAY_OIDC_FILE` when configured.
2. After sign-in, the management callback passes verified claims to `Provider.identify`.
3. Group mappings must resolve to one distinct role. Ambiguous or unmapped claims fail sign-in.
4. The management application stores a `Session` containing the actor, role, expiry and CSRF token.

## Related documentation

[Package overview](../README.md) · [Managed access](../../../docs/handbook/operations/access.md) · [Customer tests](../../../tests/test_customer.py)
