# Manage inference access on one host

[Create a key](../../how-to/create-an-api-key.md) · [Manage keys](../../how-to/manage-api-keys.md) · [Open the console](../../how-to/start-the-console.md) · [Monitor usage](../../how-to/monitor-usage.md)

[Activate the operator CLI](../../how-to/use-the-cli.md). Run the following commands at the repository root as the operator who owns the deployment. Keep one gateway worker per store. The host account controls provisioning. In local mode the operator console grants its signed-in user management authority for this installation. See [customer operators](#customer-operators) for named access. Do not share that credential with application users.

Use the [Apple Metal rehearsal](../../how-to/getting-started.md#verify-access-and-recovery-on-apple-metal) to check disposable grants and recovery. The gateway authorizes callers by key. Restrict connectivity separately. On a shared network, route permitted services through an internal HTTPS proxy and keep the engine and management endpoints off the application network.

See [security layers and responsibilities](security-layers.md) for customer controls and outstanding deployment checks.

See [how a service account limits its keys](customer-workflow.md#how-a-service-account-limits-its-keys) for a worked permissions example and [where the records live](customer-workflow.md#where-the-records-live) for the database diagram.

## First key

Choose the public model name you intend to deploy. Without a configured alias, use the exact checkpoint repository ID. The example uses `local-chat`. Grant only what the application needs. Chat uses discovery, counting and generation.

```sh
gateway accounts create documents --owner platform \
  --scope models:read --scope inference:generate --scope inference:tokenize \
  --model local-chat --rpm 30 --concurrent 2 --daily 100000

GATEWAY_API_KEY="$(gateway keys issue --account documents \
  --name playground --days 90 --model local-chat \
  --scope models:read --scope inference:generate --scope inference:tokenize)"
export GATEWAY_API_KEY
```

Save the value once using an approved secret store. Keep shell tracing off. Run `gateway start` with that alias and `gateway smoke` to exercise the selected gateway. If a service account already exists, `make -s key-issue` prompts for fields interactively. Use the explicit flags above for automation. No GPU is needed to provision a credential.

Each key has one owner account. Access requires a valid key and active account, an allowed alias and the requested action on both grants. Account changes apply to future requests. Check alias mappings before deploying a different checkpoint under a previously authorized name. Permissions follow the name across deployments.

## Local console

On a private development machine, run `make console-local` to prepare a loopback certificate, build the interface if needed and start management. On a private Mac, `make console-trust` prepares the certificate and asks before adding SSL trust to your login keychain. Use `make console-untrust` before replacing it. Startup never changes trust. To inspect or generate only the certificate, use `make console-cert`. See [development certificate handling](../../how-to/start-the-console.md#prepare-only-the-certificate).

For a managed host, use `make console` with `CONSOLE_CERT` and `CONSOLE_PRIVATE_KEY` pointing to the site's trusted certificate for the loopback IP and matching private key. Keep these files outside the checkout. Both Make launch targets accept `CONSOLE_PORT` and run interactively. To invoke the underlying CLI directly after `make console-build`, run

```sh
gateway console --cert "$CONSOLE_CERT" --key "$CONSOLE_PRIVATE_KEY"
```

Open [the local console](https://127.0.0.1:8443/console/). Use **Operator sign-in** with the credential displayed in the controlling terminal. The operator session expires after 30 minutes. Sign out to invalidate a session. Stop and restart the management server to replace its launch credential and invalidate every session. Use `--port` for another free local port, distinct from the inference port and Apple's 8001. Keep management local.

1. Open **API Keys** and expand **Service accounts**. Create a named account with an owner, permitted aliases and grants. Leave optional ceilings blank to use only deployment and key limits.
2. Select **Create API key**, choose an account and expiration, apply a preset or choose individual permissions, then select the model names. Review the grants before issuing.
3. Copy the secret before closing the dialog. A lost secret requires replacement. **Create or manage API keys** in Chat opens a new tab. Paste a Playground key into Chat manually for a local test. Management operates independently from model startup.
4. Expand a credential for its ID, permissions, usage and actions. Rotate by creating a replacement, switching the client and checking a successful call before revoking the old key.

Before connecting, the local Chat form checks gateway readiness through `/console/gateway-status`. The console queries the configured loopback gateway’s `/readyz` without forwarding credentials and returns only a status. An empty model list after authentication means the deployed name falls outside the key’s effective permissions. Check both the service account and the key.

The inference listener still serves Chat alone at `/console/`. An inference key cannot authenticate an operator. The local console relays only Chat endpoints to the configured gateway port. Protect the inference listener with the site's HTTPS proxy before network access and keep the probes local. For a shared browser application, keep service credentials in its trusted backend.

## One-time collection

Use the [application onboarding guide](../../how-to/onboard-a-consumer.md) for the administrator and recipient steps. **Reveal immediately** issues a key during creation. **One-time collection link** instead saves a pending authorization and a hash of a random link token in the access database. The administrator receives the URL once. The recipient page at `/collect/` has no operator navigation or management privileges.

| Lifetime | Behavior |
| --- | --- |
| Collection window | The console defaults to 15 minutes and offers 1, 5, 15, 30 or 60 minutes. The server checks the deadline on preview and claim. |
| Managed recipient session | Up to five minutes after the identity callback, bounded by the ID token expiry. Reopen the original uncollected link to sign in again. |
| Secret display | Two minutes on the recipient success page. **Finish** clears it earlier. The immediate administrator dialog is a separate workflow. |
| API key | 1–365 days from issuance. The collection window and display timer do not shorten this lifetime. |

The browser removes the fragment from the address bar and sends the token in a same-origin HTTPS request. Treat the full link as a secret. Opening the page only previews the grant. An explicit claim rechecks current account permissions, creates one hashed credential, consumes the authorization and records the event in a single transaction. Losing the response cannot be fixed by reopening a used link.

Operators can cancel pending links. Disabling an account cancels its pending links. Narrowing grants cancels incompatible links. Expiration is enforced at request time and recorded when management refreshes collection history. Restoring a backup cancels pending links and revokes restored credentials. Review account changes since the backup before issuing replacements.

## Managed collection

Local development uses the HTTPS loopback console origin and bearer-only collection. At a managed site, configure [customer operators](#customer-operators) and set these **management service environment variables** before restarting the console.

| Variable | Example | Behavior |
| --- | --- | --- |
| `GATEWAY_PUBLIC_BASE_URL` | `https://inference.customer.internal/v1` | Advertised consumer API endpoint. Required to issue links in managed mode. Local mode defaults to the configured loopback gateway plus `/v1`. |
| `GATEWAY_COLLECTION_ORIGIN` | `https://credentials.customer.internal` | Bare HTTPS origin. Defaults to the management origin. A separate hostname requires OIDC. |

These settings do not open a port, change DNS or install certificates. When recipients cannot access the administration network, use the separate recipient hostname in the [proxy example](../../../deploy/ingress.conf). Expose only `/collect/` and its children on that host. Preserve its Host header and keep administration and inference routes separate. Register the exact additional callback `https://credentials.customer.internal/collect/callback` for the existing OIDC client, substituting the configured origin. Keep the operator callback registered too.

The administrator enters the exact OIDC `sub` for this provider and client, which may differ from the employee's email or login name. The gateway binds the grant to the issuer and subject. A recipient does not need an operator group. The collection sign-in uses a separate cookie and grants no administrator session. Test both the intended recipient and an unrelated identity before opening the service to applications.

## Change and revoke

```sh
gateway accounts list
gateway keys list
gateway keys inspect "$KEY_ID"
gateway usage
```

Account and key listings, key inspection and usage accept `--json` and preserve the default JSON arrays. Audit exports JSON lines. Follow [key rotation and revocation](../../how-to/manage-api-keys.md#rotate-a-key) for the safe sequence. Rotation emits a new secret once and leaves the original active until explicit revocation. The public ID is between `gw_` and the first period. `accounts update` replaces the full account configuration, including optional limits. `keys edit` replaces grants and name, retaining the original expiration. Use `--help` for required fields. `accounts disable documents` blocks every key on the account and has no undo command. Revocation blocks subsequent requests. The console hides revoked records by default. Choose **Revoked** or **All statuses** to review them. To terminate existing streams during an incident, stop the serving processes using the [shutdown procedure](startup.md#recover-or-stop). An empty store permits startup and denies inference.

## Upgrade from file verifiers

Pause traffic and stop old writers and serving processes. Back up the entire private state directory with restricted permissions. Create the required accounts. For each old public key ID, run a dry run with explicit grants and then repeat with `--apply`.

```sh
gateway keys migrate "$KEY_ID" --account documents \
  --name legacy --days 30 --model local-chat \
  --scope models:read --scope inference:generate
```

Verify the inventory and test a permitted request, a denied action and a revoked credential before reopening traffic. The importer copies the verifier, preserves the client secret and rejects duplicate IDs. Legacy files remain on disk but cannot authenticate directly. Do not restart an old binary against these stale records. For recovery, keep traffic closed while restoring a matched version and backup. Reconcile all revocations, expiration dates and access restrictions first. Keep traffic closed if the previous version cannot enforce them.

## State and limits

- `.gateway/keys/access.sqlite3` holds accounts, hashed verifiers, grants and operator change history. The NVIDIA gateway mounts this directory read-only.
- `.gateway/usage/usage.sqlite3` holds generation records and reservations. Daily allowances use UTC days and span all keys on an account. Usage reports group charges by credential. The provisional count includes unsettled requests across days. Audit retention and encrypted backups are site responsibilities.
- The [gateway policy](gateway-api.md#gateway-policy) bounds all clients. Short-term rate and concurrency limits live in one worker. The durable ledger reserves prompt plus allowed output before generation and settles reported completion usage. Missing usage or interrupted dispatch retains a provisional charge. Investigate provisional records before adjusting an account allowance. There is no automatic refund for ambiguous outcomes.

## Customer operators

[Install and hand over the platform](../../how-to/customer-installation.md) covers release verification, offline operation, identity configuration, ingress, secret delivery and recovery.

| Role | Authority within management |
| --- | --- |
| Platform | Provision credentials, review audit, inspect usage and launch explicitly approved profiles |
| Access | Provision accounts and credentials, inspect deployment and usage |
| Auditor | Read inventory, policy, usage and audit without changing grants or launching profiles |

The CLI uses effective host identity and relies on OS authorization. Never grant untrusted users access to the service account, Docker or writable state. A service identity shared by several people cannot provide individual attribution through the CLI. Use named console sessions and keep independent host logs.

OIDC uses the configured issuer and subject, validated group claims and an optional required assurance value. A user must match exactly one role. Session expiry is the earlier of ID token expiry and 30 minutes. Role changes apply on the next sign-in. Restart management to invalidate all sessions immediately. Local sign-out does not end the upstream SSO session. Customer identity policy controls MFA. For protocol details see [OpenID Connect Core](https://openid.net/specs/openid-connect-core-1_0.html) and [OAuth security best current practice](https://www.rfc-editor.org/rfc/rfc9700.html).

A service account identifies a workload. Its owner is descriptive metadata. Human application permissions belong to the customer backend. The operator console's Chat is a technical playground. Grant access independently of employee SSO. A successful readiness response does not imply the existence of a generation key, and a matching generation key does not guarantee available capacity or permission to discover or count tokens.
