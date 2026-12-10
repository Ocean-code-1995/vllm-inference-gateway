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
  const response = await fetch(path, {
    headers,
    signal,
    cache: "no-store",
    ...(payload ? { method: "POST", body: JSON.stringify(payload) } : {}),
  });
  if (!response.ok) {
    const data: unknown = await response.json().catch(() => null);
    const message =
      data && record(data).error
        ? record(record(data).error).message
        : undefined;
    const id = response.headers.get("x-request-id");
    throw new Error(
      `${response.status} · ${typeof message === "string" ? message : response.statusText}${id ? " · Request " + id : ""}`,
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
  const model =
    Array.isArray(data) && data.length ? record(data[0]).id : undefined;
  if (typeof model !== "string") throw new Error("No model is ready.");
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
