# Give an application access with a one-time link

Use this workflow when an operator approves access and a deployment engineer installs the key. On a private Mac you can play both roles in separate browser windows. A single agent application serving many employees usually needs one service account per environment. Give independent applications their own accounts so you can set budgets and revoke access separately.

Start with a [running console](start-the-console.md). For a customer deployment, configure [managed collection](../handbook/operations/access.md#managed-collection) first. If you are injecting a secret directly through deployment tooling, use the [protected file workflow](customer-installation.md#5-start-and-authorize-the-first-workload) instead.

## Administrator

A useful request in the customer’s approval system might read “Our document analysis backend needs to generate summaries and count tokens on `government-assistant`. We expect 500 documents per day.” Ask for typical input and output lengths and peak concurrency before agreeing to a budget. A document count alone cannot determine token demand. See the [customer workflow](../handbook/operations/customer-workflow.md) for an example with several keys.

1. Confirm the application owner, environment, public model name, operations, daily token budget and recipient. For example, an agent that lists models and generates replies needs `models:read` and `inference:generate`. Add `inference:tokenize` for the Chat playground.
2. Open **API Keys → Service accounts → Create service account** or review the existing account. For example, use `agent-production` and set **Owner** to the responsible team. Select **Add a deployed model** and set the approved limits. All keys on this account share its daily budget.
3. Choose **Create API key**. Enter the key name, select the account, set the lifetime in days and choose only the approved scopes and models.
4. Under **Delivery method**, choose **One-time collection link**. Select a collection window. In managed mode enter the recipient's exact OIDC subject for this client. The owner label does not grant collection rights.
5. Choose **Create collection link**. **Copy handover details** gives you a summary without the link or secret. **Copy link** gives you the sensitive one-time URL. Send it through an approved private channel. After **Done**, you can cancel the link but cannot display it again.

The link appears under **Pending collections**. No API key exists yet. On your Mac, open the link in a private window on the same machine. Anyone with the link and access to that local endpoint can collect it. Never send a `127.0.0.1` address to another computer.

## Recipient

1. Open the link. At a managed site, sign in with the assigned company identity. You should see **Your access is ready** without the operator navigation.
2. Check the service account, model, permissions and limits. Prepare the approved secret store before clicking **Collect API key**.
3. On **API key collected**, use **Copy key** to save the secret immediately. The link is already invalid. The page clears the secret after two minutes or when you select **Finish**. Clearing the page does not erase the clipboard or revoke the credential.
4. Use **Copy connection details** for the base URL and model. Replace the placeholder through runtime secret injection. The URL already includes `/v1`. The [client guide](connect-a-client.md) uses a separate convention where `GATEWAY_URL` omits that suffix.
5. Run a permitted request from the consuming backend. For a Mac test with a Playground key, return to **Chat**, paste the key and send a short message. Keep production credentials out of employee browsers.

## Confirm delivery or recover

Refresh **API Keys** and check **Collection history** for the issued key ID. Confirm the application can generate and [check usage](monitor-usage.md). A collected status confirms issuance. Only a successful application request confirms integration.

| What happened | What to do |
| --- | --- |
| The link was lost or sent to the wrong person | Use **Cancel link** immediately. If already collected, revoke the issued key and investigate before reissuing. |
| Collection is unavailable | Check expiry, cancellation, recipient identity and account permissions. If the link is still pending, reopen the full original link. |
| The browser closed or the response was lost after clicking Collect | Check history before retrying. Revoke any issued key whose secret was lost, then create a fresh link. |
| A working key needs replacement | Issue a second key using a new link. Confirm a successful request with it before [revoking the original](manage-api-keys.md). |
| The console has no delivery option | Restart the updated management service and reload the page. In managed mode also check the advertised API endpoint. |

See [one-time collection](../handbook/operations/access.md#one-time-collection) for timing, authorization and recovery behavior.
