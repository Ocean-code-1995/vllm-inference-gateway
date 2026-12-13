# Troubleshoot startup

[Activate the operator CLI](use-the-cli.md) before running `gateway` commands.

Use the gateway address printed by `gateway start`. The default probes are local and require no key.

```sh
curl -sS -i http://127.0.0.1:8000/healthz
curl -sS -i http://127.0.0.1:8000/readyz
```

## Identify the first failing check

A model can start with zero keys. Check each layer in order before redeploying.

| Check | Evidence | What it establishes |
| --- | --- | --- |
| Gateway online | Local `GET /healthz` returns 200 | The API process responds. |
| Model ready | Local `GET /readyz` returns 200 with the expected public name | The engine reports the selected model ready. |
| Generation access | **Overview → Generation access** shows **Configured** | At least one active key grants generation for that name. A pending collection alone does not count. |
| Application connected | The [client](connect-a-client.md) completes a permitted request with its own key | This workload can use the configured endpoint and model. |

If Overview shows **No matching key** while the model is ready, check the exact public alias on both the account and key. For example, a grant for `local-chat` does not cover `mlx-community/Qwen3-0.6B-4bit` unless the deployment actually serves the alias `local-chat`.

## Common symptoms

| Symptom | Next check |
| --- | --- |
| Connection refused | Check the active port and launcher output. Port 8443 belongs to the operator console. |
| No usable credential | [Issue a key](create-an-api-key.md) or [import an existing verifier](manage-api-keys.md#migrate-a-file-verifier). |
| Profile missing or invalid | Run interactive `gateway start` and review the reported field. Check the [profile directory and settings](../handbook/operations/startup.md#serving-profile-settings). |
| Healthy process, readiness returns 503 | Follow the engine logs printed at launch. Check checkpoint access, available memory and image support. |
| Ready, but no model in discovery | Compare the name in readiness with the model grants on both the account and key. |
| Smoke test fails with 401 or 403 | Check the shell credential, expiry, account status and the discovery and generation scopes. |

For a failed replacement, use the [last working profile](../handbook/operations/startup.md#recover-or-stop). After correcting the problem, repeat startup and verify `gateway smoke` prints **PASS**.
