# Call the authenticated gateway

The gateway listens at `http://127.0.0.1:8000`. Use the [startup guide](startup.md) to issue a client key, export `GATEWAY_API_KEY`, and start the model. For remote clients, terminate TLS at a reverse proxy and keep infrastructure probes private.

## Public API contract

Send `Authorization: Bearer <key>` on discovery, capability and chat requests. Revocation takes effect on the next request.

| Method and path | Result |
| --- | --- |
| `GET /v1/models` | Read the served model ID from `data[].id`. |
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

## Limits and errors

A single gateway worker admits 60 authenticated requests per key per rolling minute and two concurrent chats per key. A chat body can be up to 8 MiB and has 30 seconds to arrive. The gateway allows three seconds to connect to the engine or acquire a connection, 15 seconds to write, and 90 seconds of read inactivity.

Each response carries `X-Request-ID`. Before streaming begins, gateway errors include `error.message` and `request_id`. Check the bearer key for 401, the model and message content for 400, the body size for 413, and per-key quotas for 429. For 503, check readiness and the deployment logs.

## Test a model in the browser

On Apple Silicon, run `make console-build` with Node.js 24 and npm installed, then run `make start`. The NVIDIA gateway image builds the console during its Docker build. Open [Model Test Chat](http://127.0.0.1:8000/console/) and connect with a gateway key from `make -s key-issue`.

Choose an example or type a message. The counter shows prompt tokens against the deployment's context window and reserves 256 tokens for the reply. Stop keeps the visible reply for the next turn. New chat clears the conversation. Refreshing clears both the transcript and the key.

The authenticated `POST /gateway/v1/token-count` route accepts the chat request shape and returns `prompt_tokens` using the active engine's tokenizer and chat template.
