export type Content =
  | { type: "text"; text: string }
  | { type: "image_url"; image_url: { url: string } };
export type Message = {
  role: "user" | "assistant";
  content: string | Content[];
};
export type Input = {
  model: string;
  messages: Message[];
  chat_template_kwargs: { enable_thinking: false };
};
export type Deployment = { model: string; window: number; imageLimit: number };
export const REPLY_TOKENS = 256;

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value))
    throw new Error("Invalid gateway response.");
  return value as Record<string, unknown>;
}
function integer(value: unknown): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0)
    throw new Error("Invalid gateway count.");
  return value;
}
const offline =
  "Cannot reach the inference gateway. Start it in another terminal with make start TARGET=apple or make start TARGET=nvidia. If it’s running, check GATEWAY_PORT in both terminals.";
const waiting =
  "The gateway is online, but the model is not ready. Wait for Ready in the gateway terminal, then try again. Check startup logs if loading stalls.";

export async function gatewayNotice(signal: AbortSignal): Promise<string> {
  const response = await fetch("/console/gateway-status", {
    signal: AbortSignal.any([signal, AbortSignal.timeout(5000)]),
    credentials: "omit",
    cache: "no-store",
  });
  if (response.ok) {
    const { status } = record(await response.json());
    if (status === "ready") return "";
    if (status === "offline") return offline;
    if (status === "waiting") return waiting;
    if (status === "configuration")
      return "Check GATEWAY_PORT. The gateway and console need different ports.";
  }
  return "Could not check gateway status. Try Connect or restart the console.";
}

const changedModel =
  "The selected model is no longer served by this gateway. The deployment may have changed.";

function requestError(
  status: number,
  path: string,
  message: string,
  reason: unknown,
) {
  if (reason === "unknown_model")
    return path.endsWith("/capabilities")
      ? changedModel + " Choose Connect again to load the current model."
      : changedModel +
          " Copy any text you want to keep, then disconnect and reconnect to load the current model. Disconnect clears this chat.";
  if (status === 401)
    return "API key rejected. Check the full key and whether it expired or was revoked. Use an inference API key, not the operator credential.";
  if (status === 403) {
    const scope = path.endsWith("/token-count")
      ? "inference:tokenize"
      : path.endsWith("/completions")
        ? "inference:generate"
        : "models:read";
    return (
      "Access denied. Check " +
      scope +
      " and the allowed models on both the service account and API key. If the deployment changed, verify the new public model name."
    );
  }
  if (status === 503) {
    if (message === "Gateway unavailable.") return offline;
    if (!message)
      return "Gateway unavailable. Check the gateway process and GATEWAY_PORT.";
    if (
      reason === "model_unavailable" ||
      message.startsWith("Model unavailable.")
    )
      return waiting;
    if (reason === "capacity_limit")
      return "Generation capacity is full. Retry when another request finishes.";
  }
  if (status === 429) return message + " Check usage limits before retrying.";
  return message || "Gateway request failed. Check the gateway logs.";
}

async function request(
  path: string,
  key: string,
  signal: AbortSignal,
  payload?: object,
): Promise<Response> {
  const headers = {
    Authorization: "Bearer " + key,
    "Content-Type": "application/json",
  };
  let response: Response;
  try {
    response = await fetch(path, {
      headers,
      signal,
      cache: "no-store",
      ...(payload ? { method: "POST", body: JSON.stringify(payload) } : {}),
    });
  } catch (error) {
    if (signal.aborted) throw error;
    throw new Error(
      "Connection failed. Check that the console or gateway is still running, then retry.",
    );
  }
  if (!response.ok) {
    const data: unknown = await response.json().catch(() => null);
    const error =
      data && typeof data === "object" && "error" in data ? data.error : null;
    const detail =
      error && typeof error === "object" && !Array.isArray(error)
        ? record(error)
        : {};
    const message = requestError(
      response.status,
      path,
      typeof detail.message === "string" ? detail.message : "",
      detail.reason,
    );
    const id = response.headers.get("x-request-id");
    throw new Error(
      `${response.status} · ${message}${id ? " · Request " + id : ""}`,
    );
  }
  return response;
}
export async function connect(
  key: string,
  signal: AbortSignal,
): Promise<Deployment> {
  const { data } = record(
    await (await request("/v1/models", key, signal)).json(),
  );
  if (!Array.isArray(data))
    throw new Error(
      "Invalid model list. Check the gateway address and version.",
    );
  if (!data.length)
    throw new Error(
      "Gateway connected, but this key has no matching model. In API Keys, check that the service account and the key both allow the exact public model name shown in the gateway terminal. Then choose Connect again.",
    );
  const model = record(data[0]).id;
  if (typeof model !== "string" || !model.trim())
    throw new Error("Invalid model ID in gateway response.");
  const alias = model.split("/").map(encodeURIComponent).join("/");
  const caps = record(
    await (
      await request(
        "/gateway/v1/models/" + alias + "/capabilities",
        key,
        signal,
      )
    ).json(),
  );
  if (typeof caps.model === "string" && caps.model !== model)
    throw new Error(
      "The gateway returned settings for a different model. Choose Connect again to refresh the model. If this continues, check the deployment configuration.",
    );
  if (caps.model !== model || !Array.isArray(caps.inputs))
    throw new Error("Invalid deployment capabilities.");
  return {
    model,
    window: integer(caps.max_model_len),
    imageLimit: caps.inputs.includes("image")
      ? integer(caps.images_per_request)
      : 0,
  };
}
export async function countTokens(
  key: string,
  input: Input,
  signal: AbortSignal,
): Promise<number> {
  return integer(
    record(
      await (
        await request("/gateway/v1/token-count", key, signal, input)
      ).json(),
    ).prompt_tokens,
  );
}
export async function streamChat(
  key: string,
  input: Input,
  signal: AbortSignal,
  onText: (delta: string) => void,
): Promise<number | null> {
  const res = await request("/v1/chat/completions", key, signal, {
    ...input,
    stream: true,
    stream_options: { include_usage: true },
    max_tokens: REPLY_TOKENS,
  });
  if (
    !res.body ||
    !res.headers.get("content-type")?.startsWith("text/event-stream")
  )
    throw new Error("Expected a chat stream.");
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  let outputTokens: number | null = null;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) throw new Error("Stream ended before [DONE].");
      pending += value;
      let boundary: RegExpExecArray | null;
      while ((boundary = /\r?\n\r?\n/.exec(pending))) {
        const frame = pending.slice(0, boundary.index);
        pending = pending.slice(boundary.index + boundary[0].length);
        const data = frame
          .split(/\r?\n/)
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).replace(/^ /, ""))
          .join("\n");
        if (!data) continue;
        if (data.trim() === "[DONE]") return outputTokens;
        const event = record(JSON.parse(data));
        if (event.error) throw new Error("Model stream reported an error.");
        if (!Array.isArray(event.choices))
          throw new Error("Invalid stream event.");
        if (
          event.usage &&
          typeof event.usage === "object" &&
          "completion_tokens" in event.usage
        ) {
          const count = event.usage.completion_tokens;
          if (
            typeof count === "number" &&
            Number.isSafeInteger(count) &&
            count >= 0
          )
            outputTokens = count;
        }
        for (const choice of event.choices) {
          const content = record(record(choice).delta).content;
          if (typeof content === "string" && content) onText(content);
        }
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}
