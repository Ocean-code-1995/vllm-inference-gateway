# Security layers and responsibilities

Use this page to decide who owns each control and what still needs evidence before a single-node deployment goes live. **Internal** means the gateway enforces the control. **External** means the customer or consuming service operates it. **Shared** means the repository supplies part of the solution and the site must complete it.

For example, the customer firewall decides whether a document service can reach the HTTPS endpoint. The gateway checks whether its key can generate with the requested model and whether capacity and budget remain. The document service decides which employee may read a document. A caller with a copied bearer key and network access can use that key's permissions until it expires or is revoked.

## Internal controls

| Layer | What the gateway enforces | How to check it |
| --- | --- | --- |
| API keys | Stores a hash verifier. Checks account status, key validity, expiry and revocation. Rotation lets operators test a replacement before revoking the old key. | Confirm anonymous discovery and a revoked key return 401. Confirm the replacement works. |
| Credential handover | A pending link can issue one key after an explicit claim. Managed collection checks issuer and recipient subject. | [Collect a test key](../../how-to/onboard-a-consumer.md), check that replay fails and verify that an unrelated identity cannot claim another link. |
| Model and operation permissions | Applies the intersection of service account and key grants. Scopes cover discovery, generation and token counting. | Use a key for another alias. Expect empty discovery with read permission and 403 on token counting for the deployed model. |
| Resource limits | Bounds request size, output tokens, per-key rate and concurrency, and shared generation and counting capacity. Account budgets are optional. | Inspect [gateway policy](../../../config/gateway.yaml) and [account limits](../../how-to/monitor-usage.md). Test exhaustion with a disposable account. |
| Operator access | Separates operator sessions from inference keys. Local mode uses a per-run credential. Named operator mode enforces role permissions. Management writes check origin and session protections. | Confirm an inference key cannot administer accounts. In named mode confirm an auditor cannot change grants. |
| Usage and audit | Records generation usage and administrative events in local stores. | Generate once, revoke the test key and check **Usage** and **Audit log**. |
| Backup and recovery | Copies stopped access, audit and usage stores plus saved deployment profiles. Restore checks integrity, writes to fresh storage and invalidates all restored keys. | Run the [Apple rehearsal](../../how-to/getting-started.md#verify-access-and-recovery-on-apple-metal). It uses disposable data and does not back up or repair the running installation. |

See [inference access](access.md) for credential and role details and [API limits and errors](gateway-api.md#limits-and-errors) for response behavior.

## Shared controls

| Layer | Repository support | Customer action still required |
| --- | --- | --- |
| Network exposure and HTTPS | Loopback host endpoints, private engine connection, HTTPS console and an [example reverse proxy](../../../deploy/ingress.conf) with separate application and administration routes. | Replace example names and subnets, install trusted certificates and restrict routes. Keep engine, probes and management off the application network. |
| Named operators | [OIDC integration](access.md#customer-operators) maps provider groups to operator roles. | If named access is required, register the client, enforce MFA at the provider and test role mapping and removal. Local sign-in alone cannot identify individual administrators. |
| Capacity | Configurable limits and usage accounting. | Measure the chosen model on the target hardware and set workload budgets. Defaults do not establish safe throughput. |
| Audit retention | Local history and CLI export. | Forward records to protected storage, define retention and assign incident responders. |
| Recovery | [Backup and restore commands](../../how-to/customer-installation.md#6-operate-recover-and-hand-over). | Schedule and protect backups. Files are unencrypted. Store them on encrypted storage, authenticate checksums separately and retain a copy off the host. Recover configuration, certificates, provider secrets and model artifacts separately. |

## External controls

| Owner | Outside the gateway |
| --- | --- |
| Customer network team | Firewall, routing, segmentation, private DNS and VPN where needed. |
| Customer host administrators | OS patching, service identity, filesystem permissions, encrypted disks, host access and removal of installer privileges. |
| Application owner | Employee authentication, business permissions, secure storage and distribution of application keys, and deployment of replacement credentials. |

## Open checks for each customer site

Copy this checklist into the site acceptance record. Record the responsible person, date, release and evidence for each check. Mark a conditional item inapplicable only with the site's rationale.

- [ ] **Network team** confirms allowed clients reach only the intended HTTPS routes and disallowed networks cannot connect. Local listener checks alone cannot prove this.
- [ ] **Identity team** verifies operator access, role restrictions and offboarding in the selected mode.
- [ ] **Application owner** tests a permitted request, denied operation, budget exhaustion and key replacement without exposing secrets in logs.
- [ ] **Platform operator** verifies limits under representative load, cancellation and restart on target hardware.
- [ ] **Security operations** verifies audit delivery, retention and incident ownership.
- [ ] **Recovery operator** rebuilds from protected backups, reconciles changes since the snapshot, reissues approved keys and verifies old keys fail.
- [ ] **Receiving operator** repeats installation and handover without the developer's environment. Verify installation without downloads for disconnected sites.

Use the [customer installation guide](../../how-to/customer-installation.md) for the procedure and the [delivery checklist](../../todos/customer-deployment.md) for current evidence. The [OWASP REST Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html) explains why management endpoints and API keys need separate protections.
