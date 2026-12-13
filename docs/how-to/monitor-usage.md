# Monitor usage and set account limits

[Activate the operator CLI](use-the-cli.md) before running `gateway` commands.

For account totals open **Usage** after operator sign-in. Select **Refresh** to reload the ledger. For a CLI report use the same host checkout that serves the model. After sending a [test request](connect-a-client.md), run

```sh
gateway usage
gateway keys list
```

Match each `credential` to its public key ID. The report groups generation attempts by key. An empty list means this store has no recorded attempts.

- `requests` counts generation attempts recorded since midnight UTC.
- `charged` counts tokens charged since midnight UTC. Add the rows for one account to compare with its daily limit.
- `last_used` is the latest recorded generation attempt in Unix seconds.
- `provisional` counts unresolved reservations across all days. Interrupted work or missing final usage can leave the full reservation charged.

To change an account ceiling, open [API Keys](start-the-console.md) and expand **Service accounts**. Choose **Edit**, review its owner, models and permissions, then set requests per minute, concurrency or tokens per day. Save and run `gateway accounts list` to verify the updated values.

The next request uses the new limits. Rotating a key keeps account usage intact. For a 429, read the [error reason](../handbook/operations/gateway-api.md#limits-and-errors) before retrying.

## Investigate a usage spike

1. In **Usage**, compare requests and charged tokens across accounts for the current UTC day. A large request count and a large token total can point to different workloads. Token totals alone do not measure GPU utilization.
2. In **API Keys**, expand the account's keys. Compare last generation, charged tokens and provisional requests. Include revoked keys if the application rotated credentials today.
3. For example, an account with 380,000 charged tokens against a 500,000 daily allowance has 120,000 left. A generation must fit its prompt plus output ceiling into the remaining allowance. Provisional charges are already included in the applicable day's total.
4. To check a grant change, ask a platform operator or auditor to open **Audit log**. Match the public key ID, collection ID and account to the issue or collection, permission edits and revocation. Check the actor and timestamp. Named sessions identify the operator. A shared host identity cannot distinguish individual people.
5. For employee-level attribution, ask the application owner to check the application's own logs. Use public identifiers for correlation. Keep secrets, bearer headers and document contents out of incident tickets.
