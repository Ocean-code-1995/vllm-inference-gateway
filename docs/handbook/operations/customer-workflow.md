# How a customer application uses the gateway

A customer runs a document analysis service and an internal assistant against one approved model, published as `government-assistant`. Both applications can use the same endpoint. Give each backend its own service account so the customer can change the assistant's budget or revoke its access without interrupting document analysis. If only one application needs inference, one account is enough.

## Who operates what

The delivery engineer supplies a versioned release, approved model profile and recovery instructions. Customer IT owns the host, TLS, identity provider and access to the private network. The platform operator launches the model. An access administrator provisions the application after the customer approves its request. One person can perform several duties on a small installation.

The diagram shows a single-node customer deployment with an internal HTTPS proxy. Operators can change grants and review usage. The inference process reads grants and writes charges.

```mermaid
flowchart TB
    Docs[Document analysis backend] --> Proxy[Internal HTTPS proxy]
    Assistant[Assistant backend] --> Proxy
    Proxy -->|Application routes| API[Inference gateway]
    API -->|Read grants| Grants[(Access and audit)]
    API -->|Reserve and settle tokens| Usage[(Usage ledger)]
    API -->|Private credential| Engine[Private model engine]
    Admin[Operator console or host CLI] -->|Manage accounts and keys| Grants
    Recipient[One-time collection page] -->|Explicit claim| Claim[Collection API]
    Claim -->|Issue key and record collection| Grants
```

The operating-system account runs the installation. A gateway service account identifies a consuming workload. The **Owner** field names the responsible team. It grants no login rights. See [operator roles](access.md#customer-operators) and [security responsibilities](security-layers.md).

## How a service account limits its keys

Suppose the operator approves discovery, generation and token counting for `document-analysis`. The backend needs generation, a sizing job needs token counts, and a diagnostic job only needs to check discovery.

```mermaid
flowchart TD
    Account["document-analysis<br/>government-assistant"] --> App["Backend key<br/>Read and generate"]
    Account --> Sizing["Sizing key<br/>Read and count tokens"]
    Account --> Probe["Diagnostic key<br/>Read only"]
```

| Request for the approved model | Backend | Sizing | Diagnostic |
| --- | --- | --- | --- |
| `GET /v1/models` | Allowed | Allowed | Allowed |
| `POST /v1/chat/completions` | Allowed | Denied | Denied |
| `POST /gateway/v1/token-count` | Denied | Allowed | Denied |
| Manage credentials or deploy a model | Denied | Denied | Denied |

The [authentication code](../../../src/inference_gateway/access/policy.py) checks both grants on every new request. An operation and the public model name must each be present on **both** the account and the key. If the administrator removes generation from the account, the backend key loses generation on its next request. Adding it back can restore access to an existing key that still carries that scope. Revoke a key to retire it permanently.

Keys share the account's daily token allowance. Give development and production separate accounts if they need separate budgets or revocation boundaries. Follow [Onboard a consumer](../../how-to/onboard-a-consumer.md) to issue and deliver a credential.

## One employee request

Anna signs in to the document application. Its backend checks that she may read the selected document before sending any text for inference. Her browser never receives the application's key.

```mermaid
sequenceDiagram
    actor Anna
    participant App as Document application
    participant IdP as Customer identity provider
    participant API as Inference gateway
    participant Engine as Private engine
    Anna->>App: Sign in
    App->>IdP: Authenticate employee
    IdP-->>App: Verified identity
    Anna->>App: Summarize document
    App->>App: Check document permissions
    alt Access denied
        App-->>Anna: Deny request locally
    else Access granted
        App->>API: POST /v1/chat/completions with backend key
        API->>API: Check grants and capacity
        API->>Engine: Count prompt tokens
        Engine-->>API: Prompt count
        API->>API: Reserve budget for this account
        API->>Engine: Generate if admitted
        Engine-->>API: Stream tokens and final usage
        API-->>App: Forward stream
        App-->>Anna: Display summary
    end
```

The successful branch assumes sufficient capacity and budget. See [limits and errors](gateway-api.md#limits-and-errors) for rejection and retry behavior. The application's own authorization records answer which employee requested a document. The gateway can attribute inference to the account and key. A shared key alone cannot identify Anna.

Customer OIDC sign-in can identify an operator or a designated key recipient. The resulting identity checks belong to management and collection. Inference uses the opaque application key. The gateway authenticates separately to the private engine. The console's **Chat** is a test client for operators.

## Where the records live

This diagram shows logical relationships. A link can expire without producing a key, and an immediately issued key has no collection record.

```mermaid
erDiagram
    ACCOUNTS ||--o{ CREDENTIALS : owns
    ACCOUNTS ||--o{ COLLECTIONS : authorizes
    COLLECTIONS o|--o| CREDENTIALS : issues
    CREDENTIALS ||--o{ USAGE : incurs
    ACCOUNTS {
        string id
        json policy
        boolean disabled
    }
    COLLECTIONS {
        string id
        string status
        string recipient
        string credential
    }
    CREDENTIALS {
        string id
        string verifier
        json metadata
        int expires
        int revoked
    }
    USAGE {
        string id
        string credential
        int charge
        string status
    }
```

- `.gateway/keys/access.sqlite3` stores account policies, key verifiers, pending collection verifiers and audit events. Audit subjects can identify different kinds of records. A collection event links the public collection ID to the issued key ID.
- `.gateway/usage/usage.sqlite3` records generation reservations and charges by request, account and public credential ID. The relationship across the two SQLite files is logical. The gateway reads grants and writes usage separately.
- `.gateway/upstream.key` is the private engine credential. Never distribute it to consumers.

Keep one gateway worker per store. The SQLite ledger persists across restarts, while admission counters live in the worker. Multiple replicas would require coordinated admission and accounting. See [state and limits](access.md#state-and-limits), [usage investigation](../../how-to/monitor-usage.md#investigate-a-usage-spike) and [customer handover](../../how-to/customer-installation.md#handover-checklist).
