# Scoped inference access for a single customer site

Accepted locally on 2026-12-13 after the operator walkthrough. See the [access handbook](../../handbook/operations/access.md#first-key) and [remaining site checks](../../todos/customer-deployment.md).

Implemented and accepted locally on `feat/scoped-inference-access`. Assume one customer trust domain, one host, one gateway worker and one running model. All access checks must work offline. A site with separate tenants, multiple replicas or mandatory federated identity needs a separate deployment review.

## Review evidence

See the [operator guide](../../handbook/operations/access.md) for executable instructions. The design below records the target behavior. The implemented CLI sets grants and optional account ceilings in one create or update command. The admin service uses one trusted local OS operator per process and a random launch credential. The first release exposes Chat and API Keys. Models is a [separate workstream](../../todos/model-management-console.md). Existing gateway and Apple key-directory handoffs now point to a database inside the same directory.

- Local checks passed for the Python suite, Ruff, frontend build and browser suite. A disposable HTTPS console also passed the real operator browser workflow. A loopback gateway with a simulated engine verified discovery, capabilities, counting, SSE and usage settlement through the console on an overridden gateway port.
- The gateway acquires shared generation capacity before reserving tokens. Saturation cannot leave a reservation. Unknown outcomes retain the full provisional charge. The ledger reports unsettled requests for operator investigation. Automatic reconciliation of uncertain work is deferred.
- The model alias is an operator-controlled permission boundary. Review checkpoint changes manually. The system does not bind grants to a specific revision. Existing verifiers require per-key dry run and explicit import. Duplicate imports fail without changing existing grants.
- Apple functional inference and disposable data recovery passed. See the [handover verification](secure-api-key-handover.md) for the later implementation and remaining site checks.

## Decision

Give each application its own service account and a separate opaque key per integration or environment. An account is the stable identity that owns permissions and usage. A key is a replaceable credential. Keep the existing random secret, hashed verifier, constant-time comparison and public key ID. Use the existing OpenAI-compatible bearer header over HTTPS. Anyone holding the secret can use it, so never put a shared service key in a browser bundle.

Before this change, [key handling](../../../src/inference_gateway/api/inference/auth.py) used files. [Admission](../../../src/inference_gateway/api/inference/admission.py) applied uniform per-key limits in memory. The gateway had no account database, login, scopes or durable usage ledger today. The current console uses a manually supplied key. Keep it a trusted local testing tool until a separate shared browser sign-in design is approved.

![Proposed application and operator paths](assets/inference-access/access.png)

[Edit the access diagram](assets/inference-access/access.excalidraw)

Keep administration on the host through a restricted CLI and an authenticated local management service. The access diagram shows the CLI path. The browser uses the same underlying credential service through the management API. No public registration, administrative inference keys, Docker socket in the gateway or custom password and JWT issuer. The [management console plan](../../todos/model-management-console.md) is a separate boundary. A future remote console should use customer single sign-on through OpenID Connect, authorization code with PKCE, customer MFA and server-side sessions. Map verified issuer and subject to a local account and permissions. If accepting JWT access tokens, restrict algorithms, validate signature, issuer, audience, type and expiry, and test key rotation and outages. Never accept ID tokens as inference credentials.

For customers that prohibit stored bearer secrets, use their approved short-lived workload identity or certificate scheme before rollout. Keep the same authorization and accounting logic. An application key identifies the application. Individual end-user attribution requires a verified user identity or separate personal credentials. Ignore client-supplied identity headers.

## Console navigation and wireframes

**API Keys is a separate page alongside Chat and Models.** Use one React and TypeScript console with persistent navigation links styled as tabs. Selecting a tab changes the page in the same browser tab. Each page has a bookmarkable URL and supports reload, Back, Forward and opening in another browser tab. Keep the existing Chat entry point working.

| Page | Proposed path on the console origin | Access |
| --- | --- | --- |
| Chat | `/console/` | Test an inference key with the existing playground |
| Models | `/console/models` | Operator with model management access |
| API Keys | `/console/api-keys` | Operator with credential management access |

Show only authorized destinations and enforce access on the server even for direct links. A Chat-only visitor cannot list keys. Keep key creation, rotation and revocation entirely outside the conversation. Preserve the Chat draft, attachments, transcript and manually entered key in tab memory across same-tab navigation. Keep an active stream attached to its original conversation and show its status on the Chat tab. Returning to Chat restores the Stop control. A fresh browser tab starts with empty Chat state.

Start with these three pages. Offer account selection and creation within API Keys for authorized operators. Add dedicated Accounts, Policies and Usage pages as their workflows grow. Deployment controls can stay under Models initially. Performance and Settings can follow when there is content for them. Avoid empty navigation items.

### From Chat to API Keys

```text
+----------------------------------------------------------+
| [ Chat ]       Models        API Keys                    |
|                                                          |
| Connect to Inference Gateway                             |
| API key  [                                             ] |
| Need a key?  Manage API keys ↗ (opens in a new tab)      |
|                                              [ Connect ] |
+----------------------------------------------------------+
```

Use real links for the main navigation. An ordinary click stays in the same tab, while Cmd/Ctrl-click and the browser context menu can open a new tab. Below the Chat key field, show **Manage API keys** only to authorized operators. This shortcut always opens the API Keys page in a new tab with `rel="noopener noreferrer"`. Keep the original Chat tab untouched. The operator can copy a new Playground key and paste it into Chat manually. Never pass a credential between tabs. Other visitors see **Contact your administrator for an API key**. Provide operator sign-in separately on the local console.

### 1. Find a credential

```text
+----------------------------------------------------------------------------+
| Inference Gateway                           Engine offline   Operator menu |
| Chat             Models             [ API Keys ]                           |
+----------------------------------------------------------------------------+
| API Keys                                         [ + Create API key ]      |
| Manage credentials for your applications.                                  |
|                                                                            |
| Account [ All accounts v ]    Status [ All v ]    [ Manage accounts ]      |
|                                                                            |
| Name          Account     Key ID    Last used    Expires    Status          |
| Production    Documents   a81f...   2 min ago    72 days    Active     ...  |
| Editor        Coding      b92d...   1 hr ago     21 days    Active     ...  |
| Evaluation    Benchmark   c23e...   Yesterday    3 days     Expiring   ...  |
| Old worker    Documents   d74a...   32 days ago  -          Revoked    ...  |
+----------------------------------------------------------------------------+
```

Show only a shortened public ID in the list. Open details for the full ID, owner, effective permissions, models, policy, exact expiry and last use. The row menu offers **Edit permissions**, **Rotate**, **Revoke** and eventually **View usage**. Confirm revocation with the name, account and public ID. Keep revoked entries distinguishable from expired keys. Show **Never used** for a new key and **Unavailable** when usage cannot be read.

If there are no accounts, guide an authorized operator to create one, assign an owner, grants, models and policy, then return to key creation. For an existing account with no keys, offer **Create API key**. Distinguish an empty list from a load failure and offer retry.

### 2. Create a restricted key

```text
+------------------------------------------------------------+
| Create API key                                         [x] |
|                                                            |
| Name              [ Document Assistant - Production      ] |
| Service account   [ Documents                          v ] |
| Expiration        [ 90 days                            v ] |
| Preset            [ Chat application                   v ] |
|                                                            |
| Permissions                                                |
| [x] Read available models                models:read       |
| [x] Generate responses                   inference:generate|
| [ ] Count tokens                         inference:tokenize|
|                                                            |
| Allowed models                                             |
| [x] local-chat                                             |
| [ ] local-coder                                            |
|                                                            |
| Inherited policy   Standard                                |
| 30 requests/min, 2 concurrent, 100,000 tokens per UTC day   |
|                                                            |
|                          [ Cancel ]  [ Create secret key ] |
+------------------------------------------------------------+
```

Offer **Read only** for discovery, **Chat application** for discovery and generation, **Playground** for all three grants and **Custom** for manual selection. Constrain every preset to account grants. The example assumes Documents permits both displayed models. Show only eligible models, including approved aliases while the engine is offline. Recalculate selections when the account changes and require review of any change. Display inherited limits once enforcement is available. The lifetime and limits shown are examples.

Recheck operator authority, account status, policy, expiry and requested grants on submission. Reject stale or excessive grants, preserve safe form values on validation errors and prevent duplicate issuance on double-click or retry. If delivery is uncertain, show the resulting key ID when known and guide the operator to revoke and replace it.

### 3. Deliver the secret once

```text
+------------------------------------------------------------+
| API key created                                            |
| Document Assistant - Production                            |
|                                                            |
| [ gw_<public-id>.<one-time-secret>              ] [ Copy ] |
| Save this secret in your approved secret store now.         |
| You cannot view it again after closing this dialog.         |
|                                                            |
| API endpoint                                               |
| [ https://inference.internal/v1                 ] [ Copy ] |
|                                                            |
|                                                   [ Done ] |
+------------------------------------------------------------+
```

Return the secret only in the successful issuance response with caching disabled. Keep it only in the dialog's memory. Copy on explicit action, report clipboard failure and allow manual selection. Clear it on close, navigation or session expiry. Never put it in a URL, browser storage, logs, analytics, list response or Chat automatically. Lost secrets require replacement. For rotation, deliver the replacement, verify that the application uses it and explicitly revoke the old key.

## Two interfaces, one credential service

A trusted host administrator provisions the first operator through the CLI. Use named OS identities for local CLI access. For the browser, bind the management service to loopback, allow local access or an approved SSH tunnel, and exchange a separate operator credential for a protected, expiring server-side session. Validate origins, protect state changes against cross-site requests, and invalidate sessions on sign-out. No default password or anonymous enrollment. Session expiry clears sensitive state and requires sign-in again.

The local CLI and protected management API call the same credential service for account management, issuance, listing, inspection, permission changes, rotation, revocation and account disablement. Apply the same authorization, audit and storage rules to both. The React pages use a dedicated management client. Chat continues to use the inference client. Keep management available while inference is stopped, loading or restarting, as in the [Models plan](../../todos/model-management-console.md). An inference outage must never block emergency revocation.

### Hosting and session boundaries

Share one console host with Models. The local management service serves the React shell at the three declared routes, including direct refreshes. Preserve the existing gateway's `/console/` as a Chat-only entry point for inference clients. Never expose the management API through that listener. The operator console uses a fixed local upstream for the four supported inference routes used by [Chat](../../../ui/src/api/gatewayClient.ts). Forward the user's inference bearer header only on those calls and strip operator cookies. Preserve streaming, disconnect cancellation and the configured gateway port. No arbitrary proxy targets. Test the production build as well as Vite.

Require HTTPS for browser administration. Scope an opaque, expiring session cookie to the management host and API path with Secure, HttpOnly and SameSite=Strict. Check the session and grants on every management request. Require a CSRF token for mutations. Revoke sessions on logout and clear sensitive dialogs across tabs. A new tab may share operator sign-in but never inherits Chat state. Do not send the operator credential to the inference API.

Resolve the loopback destination through [load_connection](../../../src/inference_gateway/config/loader.py), as [smoke-stream](../../../scripts/smoke_stream.py) does. Respect `GATEWAY_PORT` from the process or repository-root `.env`. Reserve a separate management listener and avoid Apple's private engine port 8001. Keep credential operations independent of model profiles, gateway policy parsing and inference availability. Verify that a broken draft deployment cannot prevent revocation. Test Chat discovery, capabilities, token counting and streaming on an overridden port through both the [Vite proxy](../../../ui/vite.config.ts) and the built operator console. Use a permitted model with `models:read` and `inference:generate` for the smoke test and add `inference:tokenize` for Playground.

### CLI workflow

```bash
uv run gateway accounts create document-assistant --owner platform --model local-chat \
  --scope models:read --scope inference:generate --scope inference:tokenize
uv run gateway keys issue --account document-assistant --name production \
  --scope models:read --scope inference:generate --model local-chat --days 90
uv run gateway keys list
uv run gateway keys inspect "$KEY_ID"
uv run gateway keys rotate "$KEY_ID"
uv run gateway keys revoke "$OLD_KEY_ID"
```

Set KEY_ID to the issued public ID and OLD_KEY_ID to the ID being retired. Verify replacement use before revoking the old key.

## First rollout and migration

1. Build the store and CLI together before switching authentication. Allow the host administrator to provision accounts and keys with both servers stopped. Retain `make key-issue` and `make key-revoke KEY_ID=…` as wrappers. Require explicit account, model, permissions and expiry via prompts or flags. Never infer a privileged default.
2. Pause traffic and key edits. Back up the access records, dry-run legacy import, bind each approved ID and existing verifier to an account and record rejected IDs. Import transactionally and make retries idempotent. Verify at least one usable credential before cutover. Roll back offline to the previous compatible store and version, reconcile revocations and verify denial before reopening traffic. Keep access closed if these checks fail.
3. Switch both [launcher](../../../scripts/start.py) and [gateway startup](../../../src/inference_gateway/api/inference/app.py) checks, request authentication and both runtime handoffs together. Replace the verifier directory mount in [Compose](../../../compose.yaml) with the read-only access store. Update the private `GATEWAY_KEYS` handoff in Compose, [Apple launchd](../../../src/inference_gateway/runtime/apple.py) and [GatewaySettings](../../../src/inference_gateway/config/gateway.py) in lockstep. Pass the access directory separately from public configuration. Keep the writable usage directory separate when the ledger ships. Keep the private engine credential separate. Verify issuance, revocation and expiry without restarting on Apple and NVIDIA. Revoking the final key must remain possible. Block new inference until a valid replacement exists and keep CLI and management recovery available.
4. Record the authenticated account and key ID in request state. Check route grants before body processing, then check the requested alias after parsing and before any upstream work. Keep per-key limits and apply account ceilings across sibling keys. Test that a denied request never triggers tokenization or generation. Distinguish invalid credentials from a store outage.

## One request

An internal document assistant can list its permitted model and generate responses. The operator assigns the following server-side policy. Clients send only the credential and their normal API request.

```json
{
  "account": "document-assistant",
  "key_id": "4a63ca4fc688aa92aa316d70",
  "permissions": ["models:read", "inference:generate"],
  "models": ["local-chat"]
}
```

Check the active account and unexpired, unrevoked key on every request. Require both to grant the action and model. Default to denial for missing grants, unknown routes and new models. A key can only narrow its owner's access. Disable the account to block all its keys on the next request. Ordinary revocation blocks new requests. Document an emergency drain and termination procedure for active streams.

| Request | Required grant | Example result |
| --- | --- | --- |
| GET /v1/models | models:read | Filter results to permitted aliases and safe public fields |
| GET /gateway/v1/models/{alias}/capabilities | models:read plus model access | Show only permitted capabilities |
| POST /v1/chat/completions | inference:generate plus model access | Allow subject to limits |
| POST /gateway/v1/token-count | inference:tokenize plus model access | Deny with 403 |

Internal prompt counting for generation does not grant access to the standalone counting API. Give the test console all three grants if it uses all three endpoints. Scope model permissions to operator-managed aliases. Require a reviewed mapping change before redirecting an alias to another checkpoint. Do not reveal hidden models through errors or public readiness. Restrict probes to the local monitoring network. The existing ready response includes an alias.

## What lives on disk

Use SQLite on persistent local storage for this single-host design. Keep two stores so the gateway can read policy without granting itself permissions. Give only the local administrative CLI and management service write access to the policy directory. Give the gateway a separate writable usage directory. Test read-only access during live updates on Docker and Apple. Keep transactions short and never hold a transaction open during streaming.

| Store | Minimal records |
| --- | --- |
| Access | Stable account ID, kind, owner, enabled state, allowed actions and models, quota policy, key ID, verifier, narrower grants, creation, expiration and revocation timestamps |
| Usage | Account, key ID, request ID, UTC window, reserved amount, prompt and generated counts when known, outcome, settlement state and timestamps |
| Restricted audit destination | Operator identity, action, affected IDs, time and result for changes, access denials and recovery |

Start with explicit grants. Add reusable role templates only when repeated assignments warrant them. Keep human passwords and MFA with the customer's identity provider. Store no raw keys, bearer headers, prompts, images or generated text in these records. Deliver secrets once via an approved secret channel. Rotate by issuing a replacement, verifying use and revoking the old key. Enforce expiry, inventory ownership and test emergency revocation. Protect backups and prevent restored policy from silently reactivating revoked keys.

## Capacity and accounting

![Proposed reservation and settlement example](assets/inference-access/budget.png)

[Edit the usage diagram](assets/inference-access/budget.excalidraw)

Build on the [API capacity checks](../../todos/hardware-acceptance.md#api-capacity-and-output-limits) rather than adding a second admission layer. Reject oversized bodies and excessive request rates early. Bound tokenization independently. Use the deployed template to count the prompt and choose an output ceiling within the remaining context, operator limit and requested maximum. Enforce that ceiling upstream. If counting is unreliable for a modality, reject strict-budget requests for that modality until verified.

Reserve prompt plus maximum output atomically against the account's UTC daily allowance across all keys. Attach the reservation to a unique request ID. If capacity is full, release the reservation before returning 503. On disconnect propagate cancellation to vLLM and release the concurrency slot. Settle once using trusted engine usage for JSON and SSE, including cases where the client did not request usage. Preserve public framing. If usage is missing after dispatch, retain a conservative provisional charge and flag it for reconciliation. Never count SSE chunks as tokens. Release confirmed pre-dispatch failures. Reconcile stale reservations after a crash without charging twice. Attribute usage to the admission window across midnight.

Return 401 for invalid credentials, 403 for denied actions, 429 for account limits and 503 for shared saturation or unavailable policy/accounting storage. Fail closed on store errors. Preserve request IDs and safe errors. Never invent a retry delay or append a new HTTP error to a partial stream.

### Illustrative limits by owner

```yaml
# Merge these proposed fields into the existing admission mapping
admission:
  max_active_generations: 4
  max_active_token_counts: 2
  default_output_tokens: 512
  max_output_tokens: 2048
```

Example account policy managed through the credential service and stored in the access database.

```yaml
standard:
  requests_per_minute: 30
  max_active_generations: 2
  tokens_per_utc_day: 100000
```

These are illustrative numbers. The operator selects deployment capacity from repeatable public API tests on the customer hardware. Sweep concurrency across short, long, burst and mixed workloads. Record hardware, driver, runtime, checkpoint revision, context, settings, first visible text, p95 completion time, queueing, errors and memory pressure. Choose a tested level with headroom below saturation that meets the agreed latency objective. Retest after deployment changes. The customer allocates daily allowances and fairness limits.

### Compatibility with the merged gateway configuration

- **Deployment limits.** Follow the [configuration guide](../../handbook/operations/startup.md#configure-the-gateway) and [gateway policy reference](../../handbook/operations/gateway-api.md#gateway-policy). Keep the existing per-key request and concurrency limits and body cap. Add the proposed fields to [AdmissionLimits](../../../src/inference_gateway/config/gateway.py) and [gateway.yaml](../../../config/gateway.yaml) together when implementing capacity controls. Test positive integer validation, duplicate keys, unknown fields, redacted errors and field-level overrides such as `GATEWAY_ADMISSION__MAX_ACTIVE_GENERATIONS`. The snippet is a partial example and cannot be loaded by the current schema.
- **Live access decisions.** Keep account grants, model permissions, quotas and revocations in the access store. Apply changes on the next request without rewriting the [deployment snapshot](../../../src/inference_gateway/runtime/gateway.py) or restarting either service. Never put credential material in the snapshot, `.env` or model profiles. Resolve serving aliases through the existing profile loader under `model-profiles/<target>/`. A target or checkpoint change behind the same alias must follow the approved mapping.
- **Snapshot upgrades.** Extend [configuration tests](../../../tests/test_configuration.py) for three cases. Read snapshots without a policy through the existing legacy path. Recognize the exact previous policy schema and preserve its explicit values when supplying compatibility values for newly introduced limits. Require complete policy in new snapshots and use a schema version to distinguish them from old snapshots. Reject malformed or unknown versions. Keep compatibility handling in the snapshot reader so incomplete operator YAML still fails. Never use snapshot compatibility to bypass authentication.
- **Restart behavior.** Apply deployment policy changes with `make start`. Check that a policy-only change replaces the gateway snapshot while retaining the engine identity. Separately test that rotating or revoking a key changes neither identity. Include both Apple and NVIDIA in the [live hardware checklist](../../todos/hardware-acceptance.md#policy-only-restart).

## Delivery and evidence

Ship steps 1 and 2 as one cutover. Step 3 depends on the independent console host shared with Models. Step 4 can ship before model lifecycle controls by hiding unfinished pages. Do not expose the service to customer traffic before the applicable site checks pass.

1. **Scoped credentials.** Implement account records, grants and the shared credential service. Migrate existing verifiers without recovering secrets. Require operator assignment of owner, grants and expiry before enabling each legacy key. Verify backup, dry run and rollback with traffic paused. Never fall back to unrestricted file authentication. Test missing and expired credentials, key rotation, owner disablement, permission combinations, filtered discovery, hidden aliases and blocked operator access.
2. **CLI and bootstrap.** Verify initial operator setup without an active engine, scripted and interactive issuance, one-time delivery, inspection, rotation and revocation. Test that operators cannot delegate permissions they lack.
3. **Protected management API.** Verify identical enforcement and audit records through both interfaces. Test unauthenticated requests, ordinary inference keys, expired sessions, cross-origin submissions, stale grants and duplicate submissions. Confirm that an operator can revoke a key while the model is stopped and the gateway rejects it after restart.
4. **React console.** Run `npm --prefix ui test` with browser coverage for all four wireframes, empty and error states, direct links, Back and Forward, keyboard navigation, dialog focus, clipboard success and failure, and narrow screens. Check ordinary and modified navigation clicks, the new-tab shortcut, the non-operator message, a denied direct URL and manual Playground key use. Verify no secret reappears after dismissal, reload or sign-out. Test switching pages during streaming, returning to Stop, preserving the draft and isolating new tabs. Confirm that keys issued in the UI can be inspected and revoked from the CLI and vice versa.
5. **Resource limits.** Deliver the shared capacity and output controls with the existing API plan. Add the durable ledger only when enforcing cumulative quotas. Test simultaneous requests across keys, counting contention, disconnects, missing usage, duplicate settlement, restart, midnight rollover and database failures. Verify that refused requests never reach generation. Exercise the real chat template and streaming usage before enforcing a hard budget on each model.
6. **Site acceptance.** Require HTTPS at the customer boundary, private engine isolation, restricted probes, untrusted forwarding headers stripped, bounded requests, encrypted storage and backups, log redaction across proxy, gateway and engine, retention rules, revocation drills, offline operation, patching and recovery tests. Verify streaming and cancellation through the actual proxy and measure real GPU capacity. Check the customer's identity, data classification and audit requirements before approval. This plan makes no compliance claim.
7. **Later if required.** Integrate site SSO or short-lived workload credentials before allowing the corresponding remote access. No shared browser service key. Reassess storage and global limits before adding workers or hosts.

After implementation, record test evidence and remaining hardware checks in review. On acceptance update the gateway API, console and startup handbook sections, link them from the review record and archive it.

## Design references

- [OpenAI project service accounts and restricted keys](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform) and [role and key checks](https://developers.openai.com/api/docs/guides/rbac)
- [OpenAI workload identity federation](https://developers.openai.com/api/docs/guides/workload-identity-federation)
- [OWASP session management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)
- [OWASP authorization](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) and [resource consumption](https://owasp.org/API-Security/editions/2023/en/0xa4-unrestricted-resource-consumption/)
- [OAuth security best practice](https://www.rfc-editor.org/rfc/rfc9700.html) and [JWT validation](https://www.rfc-editor.org/rfc/rfc8725.html)
