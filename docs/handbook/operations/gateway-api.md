# Call the authenticated gateway

[Connect with curl or Python](../../how-to/connect-a-client.md) · [Create an API key](../../how-to/create-an-api-key.md) · [Monitor usage](../../how-to/monitor-usage.md)

By default, the gateway listens at `http://127.0.0.1:8000`. Use the [startup guide](startup.md) to issue a client key, export `GATEWAY_API_KEY`, and start the model. If you changed `GATEWAY_PORT`, use the address printed at startup throughout these examples. For remote clients, terminate TLS at a reverse proxy and keep infrastructure probes private.

With an exported application key, [run `gateway smoke`](../../how-to/use-the-cli.md#check-the-running-service) to check discovery and a streamed reply on the configured loopback port. Discovery has a five-second deadline and streaming has a 90-second deadline.

## Public API contract

Send `Authorization: Bearer <key>` on discovery, capability and chat requests. Revocation takes effect on the next request. [Account and key permissions](access.md) must both allow the active alias and the operation. Discovery and capabilities require `models:read`, chat requires `inference:generate` and explicit token counting requires `inference:tokenize`. Internal generation checks count prompts regardless of the standalone counting grant.

| Method and path | Result |
| --- | --- |
| `GET /v1/models` | Read the served model ID from `data[].id`. This is the profile’s `public-model-name` when configured, otherwise its checkpoint repository ID. |
| `GET /gateway/v1/models/{alias}/capabilities` | Use the full ID including any slash. The response includes `inputs`, `images_per_request`, `max_model_len` and `streaming`. Image input is advertised after the deployment passes an image probe. |
| `POST /v1/chat/completions` | Send a model ID and a nonempty message list. The default response is JSON. Set `stream` to `true` for server-sent events. |
| `POST /gateway/v1/token-count` | Count the supplied chat prompt with the deployed tokenizer. Requires a client key. |
| `GET /healthz` | Infrastructure liveness probe, accessible without a client key. |
| `GET /readyz` | Infrastructure readiness probe. Returns 200 with the model ID when ready and 503 while unavailable. |

With curl and jq, discover the model and stream a text response:

```sh
base=http://127.0.0.1:8000
model=$(curl -fsS -H "Authorization: Bearer $GATEWAY_API_KEY" "$base/v1/models" | jq -er '.data[0].id')
jq -n --arg model "$model" '{model: $model, messages: [{role: "user", content: "Say hello."}], stream: true}' |
  curl -sS -N -H "Authorization: Bearer $GATEWAY_API_KEY" -H 'Content-Type: application/json' \
    --data-binary @- "$base/v1/chat/completions"
```

A message can contain a text string or an ordered list of content items. For a question with an image, put `{"type":"text","text":"What does this sign say?"}` and `{"type":"image_url","image_url":{"url":"data:image/png;base64,..."}}` in the same list. Replace the ellipsis with the base64-encoded image bytes. Supported images are inline, single-frame PNG or JPEG files of up to 4 MiB decoded and four million pixels each. The deployment sets the image count limit.

Read streamed events until `data: [DONE]`. An earlier end of stream means the response is incomplete. Closing the HTTP request cancels upstream work and releases the client’s chat slot.

## Gateway policy

The shipped [gateway.yaml](../../../config/gateway.yaml) sets the defaults below. Override individual fields using the uppercase section and field joined by `__` after `GATEWAY_`. For example, `GATEWAY_TIMEOUTS__READ=120` changes the upstream read inactivity limit to 120 seconds. See [configuration and restart instructions](startup.md#configure-the-gateway).

| YAML field | Default | What it controls |
| --- | ---: | --- |
| `timeouts.connect` | 3 s | Establishing a connection to the engine |
| `timeouts.pool` | 3 s | Waiting for an available connection |
| `timeouts.write` | 15 s | Waiting to send a request chunk upstream |
| `timeouts.read` | 90 s | Waiting for the next upstream data chunk |
| `timeouts.receive_body` | 30 s | Receiving the full client request body |
| `timeouts.discovery` | 3 s | HTTP timeout used for engine model discovery |
| `timeouts.probe_interval` | 5 s | Pause between readiness probes |
| `admission.requests_per_minute` | 60 | Authenticated requests per key per rolling minute |
| `admission.max_active_generations` | 4 | Shared generation slots, including validation through stream closure |
| `admission.max_active_token_counts` | 2 | Shared tokenizer slots for internal counts and explicit requests |
| `admission.default_output_tokens` | 512 | Omitted output limit, capped by remaining context and maximum |
| `admission.max_output_tokens` | 2048 | Absolute output ceiling per request |
| `admission.concurrent_chats` | 2 | Shared active chat and token-count requests per key |
| `admission.body_bytes` | 8388608 | Maximum request body in bytes (8 MiB) |

Timeouts accept positive finite seconds. Admission fields require positive integers. New deployments require the YAML file and a complete effective policy. Duplicate YAML keys, unknown policy fields and invalid limits stop startup. Earlier snapshots with the previous three admission fields retain those values. Snapshots without policy use historical per-key defaults. Both receive the new shared and output limits above. These starting values require workload validation on each host.

## Limits and errors

A missing grant returns 403. Discovery returns an empty list for an inaccessible model. If `max_tokens` is omitted, the gateway uses the smallest of the configured default, configured maximum and context remaining after prompt counting. If an explicit limit exceeds the configured maximum, expect 400 with `output_limit`. If the request cannot fit the remaining context, expect 400 with `context_limit`. Reduce the requested output or shorten the prompt.

Shared generation saturation returns 503 with `capacity_limit`. Token counting has its own pool and returns 503 with `count_capacity` when full. This can affect both explicit counts and the prompt count before generation. An unavailable access or usage store blocks the affected requests with 503. Operator account limits apply across sibling keys. See [accounting](access.md#state-and-limits) for provisional charges.


Gateway errors before streaming carry `X-Request-ID` and the matching `request_id` in the body. Read `error.message` for guidance, `error.code` for the numeric HTTP status and `error.reason` for a stable category. For example, a 429 can have any of these reasons:

| Reason | Client action |
| --- | --- |
| `token_budget` | Reduce the request or wait for the next UTC allowance. |
| `rate_limit` | Wait the number of seconds in `Retry-After`. The gateway rounds up the remaining time until the oldest request leaves this key’s rolling window. |
| `concurrency_limit` | Wait for an active request on the key to finish or cancel one before retrying. |
| `upstream_busy` | The model server rejected the request with 429. Back off before retrying. |

Only the local rolling-window limit supplies a retry delay. For `invalid_key` (401), supply a valid bearer key. For `invalid_request`, `unknown_model` or `deployment_validation_failed` (400), correct the request. Use `GET /v1/models` to discover valid model IDs. For `body_too_large` (413), shrink the request. For a 503 such as `model_unavailable`, `vision_not_ready` or `upstream_timeout`, check readiness and use the request ID to inspect gateway logs. Health probes continue to use their dedicated response shapes. Once streaming starts, a missing `[DONE]` marks an incomplete reply.

## Test a model in the browser

Issue a key before connecting to Chat. Model startup can precede key issuance. Use the [Playground grants](access.md#first-key) for discovery, token counting and generation. On Apple Silicon, build the console with Node.js 24 and npm (`make console-build`), then run `make start TARGET=apple`. The NVIDIA gateway image builds the console during its Docker build. Once the service reports ready, open [Model Test Chat](http://127.0.0.1:8000/console/), enter the key and click **Connect**.

Choose one of the four example cards to fill the draft, or type your own prompt. Click **Send** to run it. An image attachment control appears when the deployment advertises verified image input. The counter below the composer includes the conversation history, draft and chat template. If fewer than 256 tokens remain for a reply, shorten the draft or select **New chat**.

Replies stream under the loaded model’s name. Code blocks and standalone JSON have a copy button. The badges beneath a completed reply show:

| Badge | How to read it |
| --- | --- |
| First text | Seconds from sending the request until the browser receives its first visible text. |
| Output tokens | Completion tokens reported by the runtime. Missing stream usage appears as unavailable. |
| Tokens/s end-to-end | Output tokens divided by seconds from Send to stream completion, including the initial wait. Shown when the runtime reports usage. |

**Stop** keeps the visible text for follow-up questions. Stopped and interrupted replies omit final usage and throughput. **New chat** clears the transcript and draft while keeping the connection. Refreshing or disconnecting clears the key and conversation.

The authenticated `POST /gateway/v1/token-count` route accepts the chat request shape and returns `prompt_tokens` using the active engine's tokenizer and chat template.
