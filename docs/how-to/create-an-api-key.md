# Create an API key

You can issue a key before the model is running. Use the host account that owns the deployment or sign in to the [operator console](start-the-console.md). Choose the public model name first. These examples use `local-chat`.

## Use the CLI

[Activate the operator CLI](use-the-cli.md) before running `gateway` commands.

**1. Create a service account.** This example grants the three actions needed by the Chat playground. Replace `platform` with the responsible team. If the account exists, check its grants with `gateway accounts list` and skip creation.

```sh
gateway accounts create documents --owner platform \
  --model local-chat --scope models:read --scope inference:generate \
  --scope inference:tokenize
```

**2. Issue a key.** Turn off shell tracing and capture the one-time value in this shell. Store it in your approved secret manager before closing the terminal. The gateway cannot display it again.

```sh
set +x
GATEWAY_API_KEY="$(gateway keys issue \
  --account documents --name playground --days 90 \
  --model local-chat --scope models:read --scope inference:generate \
  --scope inference:tokenize)" && export GATEWAY_API_KEY
```

For an application that only lists models and generates replies, omit the last scope from the key. For interactive prompts, use `gateway keys issue` with an existing account.

**3. Verify the record.** Extract the public identifier without printing the secret.

```sh
KEY_ID="${GATEWAY_API_KEY%%.*}"
KEY_ID="${KEY_ID#gw_}"
gateway keys inspect "$KEY_ID"
```

Check the name, account, model, scopes and expiry. An unknown ID produces an error.

## Use the console

For direct issuance keep **Reveal immediately** selected. For a recipient to collect the secret independently, follow [Onboard a consumer](onboard-a-consumer.md).

1. From Chat in the operator console, select **Create or manage API keys**. Sign in with the operator credential if prompted. Under **Service accounts**, select **Create service account** if needed. Set the ID, owner, allowed models and permissions. Use **Add a deployed model** to append the ready model without changing existing entries. If the gateway starts while the form is open, choose **Refresh**. You can also type a future public name in **Allowed models**.
2. Select **Create API key**, enter a name, select the account and set the lifetime in days. Choose **Playground** for Chat or **Chat application** for discovery and generation.
3. Select the permitted model marked **Ready** for the current deployment and review the checked permissions. Select **Create secret key**.
4. Copy the secret to your secret manager before choosing **Done**. To test it, paste it into Chat's **API key** field. Opening the key page from Chat leaves the conversation in its original tab.

When you open an account or key form, the console checks which model is ready. If your selection excludes it, the warning shows the exact name to use. Edit the service account first, then expand the key and choose **Edit permissions**. If you are preparing access for another deployment, you can still save. When the gateway is offline, verify the name after startup.

A key can only narrow the account's permissions. If a scope is unavailable, check the parent account. If you lose the secret, [replace the key](manage-api-keys.md#rotate-a-key).

Continue with [first launch](getting-started.md#2-launch-the-model) or [connect a client](connect-a-client.md). See the [access handbook](../handbook/operations/access.md) for storage and operator responsibilities.
