# Deliver and hand over a single-node inference service

The customer must be able to install, secure, operate, recover and upgrade the gateway after the delivery engineer loses access. Keep one worker per store. Track implementation here on `feat/scoped-inference-access`. Release acceptance requires observed results in the intended environment.

See the [customer workflow](../handbook/operations/customer-workflow.md) for the architecture, workload permissions and request path. Use this checklist to record deployment evidence.

## Eight phases for the first customer rehearsal

For branch acceptance, use the [existing Mac startup and Chat workflow](../how-to/getting-started.md), check usage and revocation in the UI and run `make verify-apple`. The console acts as the test client. For delegated delivery, [onboard a consumer](../how-to/onboard-a-consumer.md) and check successful collection and denied replay. No additional application or identity provider is needed for this local workflow.

| Phase | Gateway responsibility | Mac evidence and site boundary |
| --- | --- | --- |
| 1. Deliver | Delivery engineer supplies a verified release and profile. | Base staging passed. This Mac uses a provisioned checkout. A clean install remains a release check. |
| 2. Install and secure | IT controls network access, service identity and TLS. | Local operator mode and loopback bindings on Mac. Verify actual site ingress and any required identity provider at deployment. |
| 3. Deploy | Platform operator starts the model before granting access. | An empty gateway reached the running Apple engine. Use the launcher for a first deployment. |
| 4. Authorize | Access administrator issues scoped credentials per workload. | Test in API Keys. The drill also checks denied model access. Site owners control approvals and secret delivery. |
| 5. Serve inference | Authenticate the calling service and enforce its model and token permissions. | Chat and real Metal streams exercise the API. Consumer services live in other repositories. |
| 6. Operate | Review usage, audit changes, rotate and revoke. | Check the UI manually. The drill verifies rotation, revocation and settled charges. Configure retention with the site. |
| 7. Recover | Restore stopped stores, invalidate prior credentials and reissue access. | The drill compares usage and audit records and generates after recovery. Benchmarking, full host recovery and rollback need separate release tests. |
| 8. Hand over | Give operators the runbook and remove temporary installer access. | Follow the [installation guide](../how-to/customer-installation.md). Independent handover remains open on this developer-owned host. |

A connected site may use approved internal package and model repositories. A disconnected site must pass a clean installation with no dependency on developer caches or outbound downloads. Real SSO is an acceptance condition for named administration. A single trusted local operator can use the separate local mode if the site explicitly accepts its attribution limits.

## Customer journey and boundaries

1. The delivery engineer supplies a versioned, verified release with approved weights and revision, a model profile, tested limits, release notes and rollback instructions. Customer IT owns the GPU host, dedicated service identity, certificates, DNS, approved software sources, encrypted storage and backup keys.
2. A named platform administrator installs and starts the private engine and gateway. The operator provisions access independently. A smaller site may combine these duties. An auditor reviews activity without managing credentials. A delegated access administrator can manage credentials without shell or deployment rights.
3. Application owners request a model, operations and budget through the customer's approval system. Use separate service accounts per workload and environment, for example internal chat, document analysis, regulation search and batch classification. The operator records ownership, model and scope ceilings, request and concurrency limits and a shared daily allowance. A narrower expiring key goes to the backend via the approved secret store.
4. An external service calls the gateway over restricted HTTPS using its own credential. The gateway attributes usage to the workload. The calling service owns end-user authorization and keeps its key out of employee browsers.
5. The platform team rotates keys with overlap, revokes old access, reviews model replacements and investigates provisional charges. The auditor exports actor, change and usage evidence. Customer IT demonstrates recovery and revokes temporary installer access.

Use the [handover checklist](../how-to/customer-installation.md#handover-checklist) to test independent operation.

## Deployment checks for the target site

| Work | Acceptance check |
| --- | --- |
| A. Deployment before credentials | Launcher prepares an empty policy store. Runtime accepts a valid empty store, fails closed on broken state. Health, model readiness, matching access and a successful client stream are separate checks. Empty, revoked, expired, wrong-model and disabled credentials never authorize inference. Issue a first key without restarting. |
| B. Access and application integration | Preserve scoped opaque secrets, hash verification, per-key limits and account budgets from the [access review](../review/archive/inference-access.md). Test discovery, count, generation, quota exhaustion, rotation, revocation, key delivery and wrong-model recovery. Never distribute backend credentials in shared browser code. |
| C. Named operators | OIDC code flow with PKCE, MFA at the provider, verified issuer and subject, group roles, short server sessions and CSRF. Local recovery is a separate restricted mode. Exercise unassigned, auditor, access and platform roles, login failures, replay, logout and provider outage. Restrict host CLI and store access separately through OS policy. |
| D. Operations console | One React console with overview, deployment state, playground, service accounts, API keys, usage, audit and settings. Preserve independent management during model outages and tab-local Chat. Check permissions server-side and direct URLs. Use the [model management plan](model-management-console.md) for privileged deployment operations and CLI coordination. |
| E. Accountability | Inspect per-account and per-key UTC totals, provisional usage, expiry and operator events. Export structured records without request bodies or secrets. Test denied actions, changes, rotation, retention, recovery and forwarding to the site log collector. |
| F. Production installation | Deliver pinned release artifacts, checksums, offline staging, a private engine, separate management and application ingress, service startup and secret injection. Verify without egress on a clean GPU host. Test proxy TLS, streaming, blocked management and probe paths, and no direct engine access. |
| G. Capacity and recovery | Follow [API capacity checks](hardware-acceptance.md#api-capacity-and-output-limits), [NVIDIA](hardware-acceptance.md#nvidia-console) and [vision](hardware-acceptance.md#vision) where applicable. Record hardware, driver, runtime, revision, request shapes, concurrency, cancellations, latency and budget behavior. Restore consistent stores offline and reconcile subsequent revocations before reopening. Drill upgrade and rollback. |
| H. Handover | A customer operator independently restarts, deploys, grants, revokes, reviews audit and usage, restores and rolls back. Record owners, incident contacts, outstanding risks and approval. Remove installer access and repeat a permitted and denied request. |

## Decisions and release gates

Keep SQLite, one node and application-level attribution for this milestone. Multiple replicas require shared admission, durable quotas and session coordination. A separate employee-facing app, custom identity provider, built-in approval system and multi-node scheduler are outside this gateway. Customers prohibiting persisted bearer credentials need an approved alternative workload identity before use. Use the [operator CLI](../how-to/use-the-cli.md) for command names.

Keep the deployment private until identity, network, backup and hardware acceptance pass. Do not infer customer certification from local checks. Record simulated and real observations separately. Update [access](../handbook/operations/access.md), [startup](../handbook/operations/startup.md) and the [how-to index](../how-to/README.md), then move verified work to review and archive only after acceptance.

## Branch evidence and remaining work

Local review on 2026-12-13, Apple Silicon macOS. No live inference benchmark was performed for this change.

| Work | Implemented and exercised | Still required for customer acceptance |
| --- | --- | --- |
| A–B | [Startup](../../src/inference_gateway/operations/startup.py), [authentication](../../src/inference_gateway/api/inference/auth.py) and [access tests](../../tests/test_access.py). Clean launcher state, simulated engine, revoked credentials, post-start issuance and temporary secret files. | Confirm a real first stream, denied actions, approved limits, expiry and rotation using the application backend and customer vault. |
| C | [Operator identity](../../src/inference_gateway/identity/provider.py) and [identity tests](../../tests/test_customer.py). Signed test tokens, simulated HTTP token and JWKS endpoints, key rotation, authorization failures, replay and provider outage. | Verify actual group claims, MFA assurance, signing rotation, logout, callback TLS and OS privileges with the site identity team. |
| D | [Console](../../ui/src/Console.tsx), [operations](../../ui/src/Operations.tsx) and [approved profiles](../../src/inference_gateway/operations/deployments.py). Browser fixtures, a disposable HTTPS management workflow and mocked subprocess calls. | Exercise launch, restart and replacement on the GPU. The console uses host-approved profiles. General model search, arbitrary downloads and profile editing in the browser remain in the separate Models plan. |
| E | [Usage](../../src/inference_gateway/access/usage.py), event history and JSON-lines export. A read-only operator exercised the dashboard with fixture data. | Connect the customer collector, protect event integrity, validate retention and check the incident escalation process. Provider failures remain in provider-side logs. |
| F | [Release tool](../../scripts/release.py) and [service examples](../../deploy/). Staged and verified the base distribution, rejected tampering, validated Compose syntax. Synthetic Hub snapshot with external packaging commands mocked. | Build actual wheels and images on a matching Linux builder. Verify site signing, systemd, nginx, certificates, network restrictions and offline operation with no external downloads. |
| G–H | [Cold recovery](../../src/inference_gateway/operations/recovery.py) tested with disposable SQLite stores, corrupted input and revoked-on-restore secrets. [Installation and handover guide](../how-to/customer-installation.md) available. | Run load and fault tests, recover into the site's encrypted storage, drill upgrade and rollback, demonstrate independent customer operation and revoke installer access. |

The initial verification commands included `make test` (66 tests on Python 3.10 and 3.13), `npm --prefix ui run build`, `npm --prefix ui test` (9 browser tests), `uv lock --check`, `docker compose config --quiet` with dummy mount variables, and `python3 scripts/repository_structure.py --check`. The later [handover checks](../review/archive/secure-api-key-handover.md) cover the expanded suite and Apple data recovery. The operator accepted the local workflow. Site acceptance remains open.


## CLI checks before site acceptance

Repeat the [operator CLI verification](../review/archive/operator-cli.md#review-results) after a cold Apple launch and on the customer NVIDIA runtime. Verify startup and streaming from the installed bundle on an isolated host. Record the hardware, pinned model revision, runtime and workload.

## Apple site 01 observations, 2026-12-13

- `make verify-apple` passed against the running engine. This repeatable drill runs two successive in-process gateways, checks restored audit history and usage and confirms that all three earlier credentials fail. The following observations also include a separate HTTP rehearsal.

- Apple M4, vLLM Metal 0.34.0, vLLM 0.34.0+cpu, saved model profile `mlx-community/Qwen3-0.6B-4bit`, revision `73e3e38d981303bc594367cd910ea6eb48349da8`, 4,096-token context. The live endpoint confirmed the alias. Revision came from the last-good profile. The existing Metal engine remained running.
- A temporary gateway built from this checkout used an empty isolated store. Readiness succeeded and unauthenticated discovery returned 401. A different alias returned empty discovery and 403 on token counting. A matching key allowed discovery, counting and streaming. The replacement key streamed before revocation of the old key. The revoked key then returned 401.
- Three sequential text requests asked for the word OK, thinking disabled, 16 output tokens maximum. All three returned HTTP 200, OK and the terminal stream marker. Before backup the two keys each showed 21 charged tokens and zero provisional requests. This checks functionality only.
- After stopping the temporary gateway, backup and restore retained usage and invalidated previous keys. A second gateway started from restored state. A newly issued key completed the third stream. The original host stores were untouched.
- The active API, engine and console listened on IPv4 loopback ports 8000, 8001 and 8443. No external network or proxy test was performed.
- Base release staging and verification passed. A separate CPython 3.13 environment using an empty uv cache and offline mode could not retrieve a required Pillow wheel. This is expected for the base distribution. The full Linux NVIDIA offline bundle was not exercised. A working development checkout does not demonstrate a clean offline install.
