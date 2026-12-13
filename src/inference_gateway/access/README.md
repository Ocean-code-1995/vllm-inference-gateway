# Access

This package decides what an application credential permits and accounts for its token consumption. Its functions can run directly from Python without an HTTP server.

## Responsibilities

A service account sets the outer limits for its keys. Each key narrows the allowed scopes and models. The effective permissions are the intersection of the live account and key grants.

## Architecture

The inference listener reads credential policy and writes usage separately. Operators manage grants through the console or local CLI. The recipient application consumes an invitation through the same credential rules.

```mermaid
flowchart LR
    Management --> Credentials
    CLI --> Credentials
    Management --> Invitations
    Collection --> Invitations
    Invitations --> Credentials
    Credentials --> Store[(Access database)]
    Inference --> Policy
    Policy --> Store
    Inference --> Usage[(Usage database)]
```

## File structure

| File | Responsibility |
| --- | --- |
| [grants.py](grants.py) | Account, key and authenticated identity types, plus grant validation |
| [policy.py](policy.py) | Verify a credential or check whether a deployment has access coverage |
| [credentials.py](credentials.py) | Validate and change accounts and keys, including rotation and revocation |
| [invitations.py](invitations.py) | Prepare, preview, claim, cancel and list handovers |
| [store.py](store.py) | Access database transactions, schema and audit events |
| [usage.py](usage.py) | Daily reservations, settlement and reports |

## Example flow

1. [Bearer authentication](../api/inference/auth.py) extracts the key ID and calls `verify_key`.
2. The policy reads the active credential and account, checks the verifier and intersects their grants.
3. The [chat route](../api/inference/routes/chat.py) calls `reserve`. Sibling keys share the account’s daily limit.
4. `settle` records reported output once. A definitive engine rejection releases the reservation. Unknown outcomes keep the provisional charge.

## Related documentation

[Package overview](../README.md) · [Inference access](../../../docs/handbook/operations/access.md) · [Access tests](../../../tests/test_access.py)
