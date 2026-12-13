# Credential collection

The recipient opens a one-time link in a standalone page. [recipient_app](app.py) serves that page and its exchange endpoints under `/collect`.

## Responsibilities

This package checks the browser origin and request format, handles recipient sign-in when configured, and returns approved connection details. [Access](../../access/README.md) decides whether an invitation can still be claimed.

## Architecture

The [console server](../management/app.py) mounts this application locally or on a dedicated recipient hostname. Collection uses its own login flow. An administrator session grants no collection rights.

```mermaid
sequenceDiagram
    participant Page as Recipient page
    participant API as Collection API
    participant Store as Access
    Page->>API: Preview invitation
    API->>Store: Check recipient, expiry and grants
    Store-->>API: Approved details
    API-->>Page: Preview and collection ID
    Page->>API: Confirm collection
    API->>Store: Recheck and consume invitation
    Store-->>API: Newly issued credential
    API-->>Page: Show key once
```

## File structure

| File | Responsibility |
| --- | --- |
| [app.py](app.py) | Resolve public URLs, mount assets and configure the recipient session |
| [routes.py](routes.py) | Register the page, callback, preview and claim endpoints |
| [Handover.tsx](../../../../ui/src/Handover.tsx) | Render the browser flow and connection details |

## Example flow

1. The [browser entry point](../../../../ui/src/main.tsx) reads the link fragment and removes it from the visible URL.
2. `POST /collect/preview` starts identity verification when required. An approved preview returns the collection ID.
3. `POST /collect/claim` supplies that ID. [collect](../../access/invitations.py) issues a key and clears the invitation verifier in the same transaction.
4. Reopening the link cannot recover the key.

## Related documentation

[API overview](../README.md) · [Onboard a consumer](../../../../docs/how-to/onboard-a-consumer.md) · [Browser test](../../../../ui/tests/handover.spec.ts)
