# Manage API keys

Run these commands on the deployment host. You can also expand a key under **API Keys** in the [operator console](start-the-console.md) to edit, rotate or revoke it. The model may be offline.

## Find a key

```sh
uv run --locked gateway keys list
```

Set `KEY_ID` to the public `id` of the intended credential. Check its owner and model before making a change.

```sh
uv run --locked gateway keys inspect "$KEY_ID"
```

## Rotate a key

Keep the old key active until the replacement works. Run this with the gateway online and a key allowed to read models and generate.

```sh
set +x
NEW_KEY="$(uv run --locked gateway keys rotate "$KEY_ID")" &&
  GATEWAY_API_KEY="$NEW_KEY" make smoke-stream
```

After **PASS**, store the new secret, update the application and verify a real request. If the test fails, keep the old key and investigate. Rotation alone does not revoke it.

## Revoke a key

In **API Keys**, expand the key, check its ID and choose **Revoke key**. Confirm to permanently block new requests. The default **Not revoked** list hides it. Choose **Revoked** in the status filter to review its ID, revocation date and usage.

To revoke from the CLI, confirm `KEY_ID` still refers to the old key. This action cannot be undone.

```sh
make key-revoke KEY_ID="$KEY_ID"
uv run --locked gateway keys inspect "$KEY_ID"
```

The `revoked` field should contain a timestamp. Future requests with that key receive 401. Existing streams may finish. With no usable keys, startup still succeeds and inference stays blocked.

## Migrate a file verifier

Pause traffic, stop the old deployment and back up the private state directory. Create the [destination account](create-an-api-key.md#use-the-cli) without issuing a new key. Set `KEY_ID` to the legacy filename under `.gateway/keys/`, the portion between `gw_` and the first period.

```sh
uv run --locked gateway keys migrate "$KEY_ID" --account documents \
  --name legacy --days 30 --model local-chat \
  --scope models:read --scope inference:generate
```

Check the returned `validated` ID. Repeat the command with `--apply` to import. Inspect the result and test the original secret against the running gateway. To use the Playground, also grant `inference:tokenize` during migration.

Keep traffic paused until you verify grants and revocations. See [upgrade and recovery](../handbook/operations/access.md#upgrade-from-file-verifiers) before restoring an older installation.
