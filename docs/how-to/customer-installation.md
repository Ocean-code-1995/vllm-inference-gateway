# Install and hand over one customer GPU host

Use this runbook for a restricted NVIDIA installation. For a development Mac follow [Getting started](getting-started.md). The installation templates need site-specific configuration and acceptance on the target network. [Access controls](../handbook/operations/access.md#customer-operators) explains the roles and [startup](../handbook/operations/startup.md) covers supported model formats.

## 1. Agree on ownership

Customer IT supplies a Linux GPU host, Docker Compose, NVIDIA Container Toolkit, a supported driver, Python with venv and pip, systemd, TLS certificates and network rules. Assign a dedicated service identity, protected encrypted storage and an owner for secret and audit retention. Limit Docker, OS login, write access to the release, and console configuration to trusted deployment administrators. Docker control is a privileged host capability. A read-only operator must have no shell or file access through the service identity.

The application team supplies the approved workload, public model name, scope requirements and demand estimate. Record the model revision, data classification and customer approval in the site's change system. Agree on rollback and maintenance windows. The example uses a single host with a private proxy and one worker.

## 2. Stage a release on a connected build host

Use a clean reviewed checkout on a Linux builder matching the target architecture and Python minor version. Install uv, Node 24, npm and Docker. Cache the approved NVIDIA checkpoint and the exact engine image from `compose.yaml` on this builder. Check the revision and all tokenizer, weight and processor files against the approved inventory. Set `HF_HUB_CACHE` if needed. Create a [pinned profile](configure-a-model.md) outside the checkout. Run the tests and choose a new version and empty destination.

```sh
make test
make console-build
npm --prefix ui test
make release-offline RELEASE_DIR=/srv/releases/site-01 RELEASE_VERSION=site-01 RELEASE_PROFILE=/srv/approved/site.yaml
make release-verify RELEASE_DIR=/srv/releases/site-01
```

The offline target packages the Makefile and its includes, compiled UI, host wheel, locked dependency wheels, Compose files, container images, profile, snapshot and operating guides. It can require tens of gigabytes. The builder needs access to package sources. The lighter `make release-stage RELEASE_DIR=/srv/releases/check RELEASE_VERSION=check` tests distribution contents without weights, images or wheels. It is not a standalone installer.

Have the customer authenticate the manifest and verifier through their trusted signing or delivery system. Compare the SHA-256 of `release.json` through an independent channel. The included checksums detect changes but cannot establish who built the release. Reject incomplete transfers and altered manifests.

## 3. Install offline

Keep ingress closed. Transfer the verified release into a new immutable version directory under `/opt/inference`. From that directory verify before adding any local files. Ensure `release.json` says `"offline": true`. Use a matching system Python.

```sh
python3 scripts/release.py verify "$PWD"
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --find-links wheels wheels/vllm_gateway_launcher-*.whl
.venv/bin/python -m pip check
docker load -i images.tar
.venv/bin/gateway --help
```

Mount a persistent, empty, private directory at `.gateway` in the release, owned by the service account with mode 0700. For the supplied service templates use a bind mount from `/var/lib/inference` and grant the service write access there and at its mount point. Keep release code and approved profiles read-only. Point `/opt/inference/current` at this version. Set a stable `COMPOSE_PROJECT_NAME` across versions, for example `customer-inference`. Configure both service environment files with the same project name and gateway port. The templates use a local Hub snapshot and disable downloads and runtime image builds. Use a fresh release for a different offline model.

## 4. Configure administration and ingress

Review the [systemd launcher](../../deploy/inference.service), [operator service](../../deploy/console.service) and [nginx example](../../deploy/ingress.conf) with customer IT. Install reviewed copies under the site's service manager. The launcher runs `.venv/bin/gateway start` from the installation root. Use the installed executable directly for offline administration. The launcher assumes the state mount exists and the packaged profile is named `site`. Keep GPU access out of the web service unless profile deployment is explicitly approved. The two environment files are `/etc/inference/launcher.env` and `/etc/inference/operator.env`. Keep management on its own restricted hostname and subnet. Replace example hostnames and subnet ranges. Configure a default server rejecting unknown hosts. Verify the loopback certificate covers `localhost` for the template proxy and `127.0.0.1` for direct local tests. Configure internal issuer trust for both the proxy and provider client. Exclude credentials, cookies and callback query strings from all access, error and tracing systems.

Register the console as a confidential OIDC client with the exact callback `https://inference-admin.customer.internal/manage/oidc/callback`. Require authorization code, S256 PKCE, RS256 ID tokens, a groups array in the ID token and MFA in the provider. Use the actual assurance value agreed with the identity team. Use a protected secret mount for the JSON file at `/etc/inference/oidc.json`. Replace every example value. Keep secrets outside the release.

```json
{
  "origin": "https://inference-admin.customer.internal",
  "issuer": "https://identity.customer.internal/realms/site",
  "authorization_endpoint": "https://identity.customer.internal/realms/site/protocol/openid-connect/auth",
  "token_endpoint": "https://identity.customer.internal/realms/site/protocol/openid-connect/token",
  "jwks_uri": "https://identity.customer.internal/realms/site/protocol/openid-connect/certs",
  "client_id": "gateway-console",
  "client_secret": "replace-through-secret-management",
  "scope": "openid",
  "required_acr": "site-mfa",
  "groups": {
    "gateway-platform": "platform",
    "gateway-provisioning": "access",
    "gateway-review": "auditor"
  }
}
```

The service loads this file with `GATEWAY_OIDC_FILE`. For manual testing export the absolute file path in the console process environment. A configured provider disables the local credential. With no provider the interactive console uses a private terminal and loopback only. Keep the local recovery mode unreachable from the proxy. The administration service needs its own protected TLS key and certificate. Confirm service manager credential support before installation.

By default deploy from the host. To enable **Deployments** actions set `GATEWAY_DEPLOY_PROFILES=nvidia/site` in the operator service environment. The value is a space-separated list of target/profile names. Only grant this capability on a host approved for privileged deployment. Each profile must be pinned and protected against modification by browser users.

## 5. Start and authorize the first workload

If a deployment engineer will collect the credential through a browser, configure [managed collection](../handbook/operations/access.md#managed-collection) and follow [Onboard a consumer](onboard-a-consumer.md). For automated provisioning use the protected file procedure below.

1. Start the operator service and launch service. On an offline installation use the packaged executables rather than running dependency installation again. Check `/healthz` and `/readyz` locally. Confirm the model name in **Overview** and verify a keyless request to `/v1/models` receives 401.
2. Sign in with an access administrator. [Create a service account](create-an-api-key.md#use-the-console) per application and environment. Set the approved alias, scopes and shared limits. An auditor should be able to review usage without issuing keys.
3. Issue a short-lived test key, submit a streamed request with the approved backend and confirm usage. Revoke the test key and verify a new request receives 401. Confirm denied model access and scope checks. Check **Audit log**.
4. For automated secret delivery use an empty private file path on a protected temporary mount. The following example assumes the `documents` account grants these actions and the `government-assistant` alias.

```sh
.venv/bin/gateway keys issue --account documents --name production --days 90 \
  --scope models:read --scope inference:generate --model government-assistant \
  --secret-file /run/inference-delivery/documents.key
```

The CLI prints a public ID. Import the file into the site secret manager, remove the temporary copy through the site's procedure and inject the secret only into the backend. The backend authenticates employees and checks document access. Interactive Chat also needs `inference:tokenize`. Use separate keys for the playground. Rotate with `gateway keys rotate KEY_ID --secret-file NEW_PATH`, verify the replacement and revoke the old key.

## 6. Operate, recover and hand over

Use **Overview** for readiness, key coverage and upcoming expiration. **Usage** reports daily UTC account totals. Inspect per-key charges under **API Keys**. Provisional charges can span days. Investigate interrupted requests before changing budgets. **Settings** shows configured policy for the next launch. **Deployments** shows the live alias and last console job separately. Confirm revisions on the host. A reused alias transfers access to a replacement checkpoint. Review existing grants before confirming a replacement.

Export `.venv/bin/gateway audit` as JSON lines into an access-controlled collector. Deduplicate by installation and event ID, retaining a restore epoch when rebuilding from old state. Review provider login events and host administrative logs as well. Schedule exports and retention according to the site's approved policy. The local database is mutable by privileged host administrators.

For a cold backup, drain traffic, [stop inference](stop-the-gateway.md), stop administration and suspend all CLI writers. The launcher service is a one-shot launcher. Stopping its unit alone does not stop Compose containers. Run from the installation directory on customer-managed encrypted storage.

```sh
.venv/bin/gateway backup /secure/backups/site-01
.venv/bin/gateway restore /secure/backups/site-01 /secure/recovery/new-state
```

Use new paths for each operation. The backup covers SQLite policy, audit and usage plus last-good and previous profiles. Keep certificates, provider secrets, approved configuration, images and weights under their separate recovery policies. The backup files themselves are unencrypted. Restrict access to the encrypted volume and authenticate backup checksums externally. Restore verifies files and SQLite integrity and **revokes all restored keys**. Reconcile later changes to account grants, revoked identities, audit history and outstanding charges. Validate the staged state before mounting it on an isolated host, reissue approved keys and verify old keys fail. Recreate both containers so the regenerated internal credential is consistent.

For upgrades preserve the previous verified release and a cold backup. Stop workers, switch the release and state mount, start the new version and repeat acceptance. For rollback stop both services, select the last approved release with compatible state and repeat the same checks. Never reactivate an old verifier database without revocation reconciliation.

Before opening traffic verify denied access to probes and management from application networks, engine isolation, proxy streaming, TLS, token accounting and recovery after a restart. Benchmark realistic concurrency and cancellations. Record model revision, driver, runtime, hardware, workload and percentile latencies. Have customer staff demonstrate independent restart, access changes, incident review, restore and rollback. Remove installer access and record the outcome before sign-off.

## Handover checklist

Have the receiving operator complete these tasks using customer-controlled accounts and storage. Use a disposable workload and an isolated restore destination for the drill.

- [ ] Restart the deployment, confirm the approved public model and revision, and demonstrate replacement and rollback during the agreed maintenance window.
- [ ] [Onboard a test application](onboard-a-consumer.md), verify an allowed request, remove a permission and confirm the next request is denied.
- [ ] [Investigate a usage spike](monitor-usage.md#investigate-a-usage-spike), identify the grant change in the audit history and revoke the test key.
- [ ] Restore a backup, confirm pre-restore keys and pending links fail, and test a newly issued key. Record where to recover the release, weights, configuration and certificates.
- [ ] Record owners, incident contacts, remaining risks and acceptance results. Remove temporary installer access and repeat a permitted and denied request without the delivery engineer's credentials or machine.
