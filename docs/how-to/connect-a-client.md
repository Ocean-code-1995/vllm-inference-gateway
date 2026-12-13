# Connect a client

Start with a [running gateway](start-the-gateway.md) and a [key](create-an-api-key.md) exported as `GATEWAY_API_KEY` with `models:read` and `inference:generate`. Use the URL printed at startup, including any custom port. Use the site's HTTPS endpoint for remote access.

## Discover the model with curl

The examples use curl and jq. Passing the header on standard input keeps the secret out of the curl argument list.

```sh
set +x
export GATEWAY_URL=http://127.0.0.1:8000
MODEL="$(printf 'Authorization: Bearer %s\n' "$GATEWAY_API_KEY" |
  curl -fsS -H @- "$GATEWAY_URL/v1/models" |
  jq -er '.data[0].id')" && export MODEL
printf '%s\n' "$MODEL"
```

Confirm that the expected model name appears. An empty list means the active model is unavailable to this credential. Check both the account and key grants before continuing.

## Stream an answer

```sh
BODY="$(jq -nc --arg model "$MODEL" \
  '{model:$model,messages:[{role:"user",content:"Say hello."}],stream:true,max_tokens:64}')"
printf 'Authorization: Bearer %s\n' "$GATEWAY_API_KEY" |
  curl -fsSN -H @- -H 'Content-Type: application/json' \
  --data "$BODY" "$GATEWAY_URL/v1/chat/completions"
```

Expect `data:` events ending in `data: [DONE]`. Without the terminal event, treat the reply as incomplete.

## Use the OpenAI Python client

With the same three environment variables, run a one-off client using uv. The first run may need package registry access.

```sh
uv run --no-project --with openai python - <<'PY'
import os
from openai import OpenAI

client = OpenAI(
    api_key=os.environ["GATEWAY_API_KEY"],
    base_url=os.environ["GATEWAY_URL"] + "/v1",
)
reply = client.chat.completions.create(
    model=os.environ["MODEL"],
    messages=[{"role": "user", "content": "Say hello."}],
    max_tokens=64,
)
print(reply.choices[0].message.content)
PY
```

A successful call prints a reply. For 401 check the credential, for 403 check the grants, and for 429 check [usage](monitor-usage.md). See the [API contract](../handbook/operations/gateway-api.md#public-api-contract) for supported fields.
