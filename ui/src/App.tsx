import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowUp,
  ArrowUpRight,
  Braces,
  CircleStop,
  Fingerprint,
  Gauge,
  Hash,
  ListOrdered,
  LoaderCircle,
  Plus,
  SlidersHorizontal,
  Terminal,
  Timer,
  X,
} from "lucide-react";
import {
  connect,
  gatewayNotice,
  countTokens,
  streamChat,
  REPLY_TOKENS,
  type Deployment,
  type Input,
  type Message,
} from "./api/gatewayClient";
import { Markdown } from "./Markdown";

const examples = [
  {
    title: "Follow instructions",
    icon: SlidersHorizontal,
    prompt:
      "Explain why the sky looks blue in exactly two sentences. Use no word longer than eight letters.",
  },
  {
    title: "Return JSON",
    icon: Braces,
    prompt:
      "Extract the city and temperature from “It is 18°C in Berlin.” Return only JSON with the keys city and temperature_c.",
  },
  {
    title: "Remember a detail",
    icon: Fingerprint,
    prompt:
      "My test project is called Juniper. Its release day is Thursday. Acknowledge in one sentence.",
  },
  {
    title: "Stream a longer answer",
    icon: ListOrdered,
    prompt:
      "Give me ten practical tips for learning a new language. Number them and give one sentence per tip.",
  },
];
type Attachment = { name: string; url: string };
type Turn = {
  id: number;
  prompt: string;
  images: Attachment[];
  answer: string;
  status: "streaming" | "complete" | "stopped" | "interrupted";
  latency?: number;
  outputTokens?: number | null;
  elapsed?: number;
};
type Counts = { input: Input; value: number | null; error?: string };
function userMessage(text: string, images: Attachment[]): Message {
  return {
    role: "user",
    content: images.length
      ? [
          { type: "text", text },
          ...images.map(({ url }) => ({
            type: "image_url" as const,
            image_url: { url },
          })),
        ]
      : text,
  };
}
function readImage(file: File): Promise<Attachment> {
  if (
    !["image/png", "image/jpeg"].includes(file.type) ||
    file.size > 4 * 1024 ** 2
  )
    throw new Error("Choose a PNG or JPEG up to 4 MiB.");
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () =>
      typeof reader.result === "string"
        ? resolve({ name: file.name, url: reader.result })
        : reject(new Error("Cannot read image."));
    reader.onerror = () => reject(new Error("Cannot read image."));
    reader.readAsDataURL(file);
  });
}
function diagnostic(error: unknown) {
  return error instanceof Error ? error.message : "Request failed.";
}

export function App({
  managementAvailable = false,
  onStream,
}: {
  managementAvailable?: boolean;
  onStream?: (sending: boolean) => void;
}) {
  const [key, setKey] = useState(""),
    [deployment, setDeployment] = useState<Deployment | null>(null);
  const [connecting, setConnecting] = useState(false),
    [error, setError] = useState("");
  const [draft, setDraft] = useState(""),
    [images, setImages] = useState<Attachment[]>([]),
    [reading, setReading] = useState(false);
  const [turns, setTurns] = useState<Turn[]>([]),
    [sending, setSending] = useState(false);
  const [retry, setRetry] = useState(0);
  const [counts, setCounts] = useState<Counts | null>(null);
  const current = useRef<AbortController | null>(null),
    sequence = useRef(0),
    session = useRef(0);
  const composer = useRef<HTMLTextAreaElement>(null),
    end = useRef<HTMLDivElement>(null),
    follow = useRef(true);
  const input = useMemo<Input>(() => {
    const messages: Message[] = [];
    for (const turn of turns) {
      messages.push(userMessage(turn.prompt, turn.images));
      if (turn.answer)
        messages.push({ role: "assistant", content: turn.answer });
    }
    messages.push(userMessage(draft, images));
    return {
      model: deployment?.model ?? "",
      messages,
      chat_template_kwargs: { enable_thinking: false },
    };
  }, [draft, images, turns, deployment]);
  const empty = !turns.length && !draft && !images.length;
  const used = empty
    ? 0
    : counts?.input === input || sending
      ? counts?.value
      : undefined;
  const over =
    !!deployment &&
    typeof used === "number" &&
    used + REPLY_TOKENS > deployment.window;
  const canSend =
    !!deployment &&
    !!(draft.trim() || images.length) &&
    !sending &&
    !reading &&
    typeof used === "number" &&
    !over;
  useEffect(() => {
    if (!deployment || sending || empty) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const value = await countTokens(key, input, controller.signal);
        if (!controller.signal.aborted) setCounts({ input, value });
      } catch (e) {
        if (!controller.signal.aborted)
          setCounts({ input, value: null, error: diagnostic(e) });
      }
    }, 450);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [deployment, input, key, sending, empty, retry]);
  useEffect(() => {
    if (turns.length && follow.current)
      end.current?.scrollIntoView({ block: "nearest" });
  }, [turns]);
  useEffect(() => () => current.current?.abort(), []);
  function reset() {
    session.current++;
    current.current?.abort();
    current.current = null;
    setSending(false);
    setTurns([]);
    setDraft("");
    setImages([]);
    setCounts(null);
    setError("");
    setReading(false);
    follow.current = true;
  }
  const [notice, setNotice] = useState("");
  useEffect(() => {
    if (!managementAvailable || deployment || connecting || error) return;
    const controller = new AbortController();
    async function check() {
      if (document.hidden) return;
      const result = await gatewayNotice(controller.signal).catch(
        () =>
          "Could not check gateway status. Check that the console is running.",
      );
      if (!controller.signal.aborted) setNotice(result);
    }
    void check();
    const timer = window.setInterval(check, 15000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [managementAvailable, deployment, connecting, error]);
  async function unlock() {
    if (!key.trim() || connecting) return;
    setConnecting(true);
    setNotice("");
    setError("");
    const controller = new AbortController();
    current.current = controller;
    try {
      const timeout = AbortSignal.timeout(15000);
      const result = await connect(
        key.trim(),
        AbortSignal.any([controller.signal, timeout]),
      );
      if (!controller.signal.aborted) {
        setKey(key.trim());
        setDeployment(result);
        composer.current?.focus();
      }
    } catch (e) {
      if (!controller.signal.aborted)
        setError(
          e instanceof DOMException && e.name === "TimeoutError"
            ? "Connection timed out. Check the gateway terminal and try again."
            : diagnostic(e),
        );
    } finally {
      if (current.current === controller) current.current = null;
      setConnecting(false);
    }
  }
  async function attach(files: File[]) {
    if (!deployment || !files.length) return;
    if (files.length + images.length > deployment.imageLimit) {
      setError("Image limit: " + deployment.imageLimit + " per request.");
      return;
    }
    const generation = session.current;
    setReading(true);
    setError("");
    try {
      const loaded = await Promise.all(files.map(readImage));
      if (session.current === generation)
        setImages((prev) => [...prev, ...loaded]);
    } catch (e) {
      if (session.current === generation) setError(diagnostic(e));
    } finally {
      if (session.current === generation) setReading(false);
    }
  }
  async function send() {
    if (!canSend || current.current) return;
    const id = ++sequence.current,
      controller = new AbortController();
    current.current = controller;
    const start = performance.now();
    follow.current = true;
    setError("");
    setSending(true);
    setDraft("");
    setImages([]);
    setTurns((prev) => [
      ...prev,
      { id, prompt: draft, images, answer: "", status: "streaming" },
    ]);
    const update = (patch: (t: Turn) => Turn) =>
      setTurns((prev) => prev.map((t) => (t.id === id ? patch(t) : t)));
    try {
      const outputTokens = await streamChat(
        key,
        input,
        controller.signal,
        (text) => {
          const latency = (performance.now() - start) / 1000;
          if (!controller.signal.aborted)
            update((t) => ({
              ...t,
              answer: t.answer + text,
              latency: t.latency ?? latency,
            }));
        },
      );
      const elapsed = (performance.now() - start) / 1000;
      if (!controller.signal.aborted)
        update((t) => ({ ...t, status: "complete", outputTokens, elapsed }));
    } catch (e) {
      if (!controller.signal.aborted) {
        update((t) => ({ ...t, status: "interrupted" }));
        setError(diagnostic(e));
      }
    } finally {
      if (current.current === controller) {
        current.current = null;
        setSending(false);
      }
    }
  }
  useEffect(() => onStream?.(sending), [sending, onStream]);
  function stop() {
    current.current?.abort();
    current.current = null;
    setSending(false);
    setTurns((prev) =>
      prev.map((t) =>
        t.status === "streaming" ? { ...t, status: "stopped" } : t,
      ),
    );
  }
  if (!deployment) {
    return (
      <main className="start">
        <form
          className="access"
          onSubmit={(event) => {
            event.preventDefault();
            void unlock();
          }}
        >
          <div className="mark">
            <Terminal size={30} />
          </div>
          <h1>Model Test Chat</h1>
          <label htmlFor="access">API key</label>
          <input
            id="access"
            type="password"
            autoComplete="off"
            autoFocus
            disabled={connecting}
            value={key}
            placeholder="Enter your API key"
            onChange={(e) => {
              setKey(e.target.value);
              setError("");
            }}
          />
          {notice && !error && (
            <p role="status" className="notice">
              {notice}
            </p>
          )}
          {error && (
            <p role="alert" className="notice">
              {error}
            </p>
          )}
          <button disabled={connecting || !key.trim()}>
            {connecting ? "Connecting…" : "Connect"} <ArrowUpRight size={16} />
          </button>
          <small>
            {managementAvailable ? (
              <>
                Don’t have an API key?{" "}
                <a
                  href="/console/api-keys"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  Create or manage API keys ↗
                </a>
              </>
            ) : (
              "Contact your administrator for an API key."
            )}
          </small>
        </form>
      </main>
    );
  }
  return (
    <div className="shell">
      <header className="bar">
        <span>
          <Terminal size={17} /> Inference Gateway
        </span>
        <button
          className="new"
          disabled={!turns.length && !draft && !images.length}
          onClick={reset}
        >
          <Plus size={14} /> New chat
        </button>
        <button
          onClick={() => {
            reset();
            setDeployment(null);
            setKey("");
          }}
        >
          Disconnect
        </button>
      </header>
      <main className="chat">
        <div
          className="transcript"
          onScroll={(e) => {
            const el = e.currentTarget;
            follow.current =
              el.scrollHeight - el.scrollTop - el.clientHeight < 70;
          }}
        >
          {!turns.length ? (
            <section className="examples">
              <div className="mark">
                <Terminal size={36} />
              </div>
              <h1>Model Test Chat</h1>
              <div className="grid">
                {examples.map(({ title, prompt, icon: Icon }) => (
                  <button
                    key={title}
                    className="card"
                    onClick={() => {
                      setDraft(prompt);
                      composer.current?.focus();
                    }}
                  >
                    <span className="card-icon">
                      <Icon size={20} />
                    </span>

                    <strong>{title}</strong>
                    <span className="excerpt">{prompt}</span>
                  </button>
                ))}
              </div>
            </section>
          ) : (
            turns.map((t) => (
              <article key={t.id} className="turn">
                <div className="question">
                  <Markdown source={t.prompt} />
                  {t.images.map((img, i) => (
                    <img key={i} alt={img.name} src={img.url} />
                  ))}
                </div>
                <div className="answer">
                  <small title={deployment.model}>
                    <Terminal size={14} />
                    {deployment.model.slice(
                      deployment.model.lastIndexOf("/") + 1,
                    )}
                  </small>
                  {t.answer ? (
                    <Markdown source={t.answer} />
                  ) : t.status === "streaming" ? (
                    <LoaderCircle className="spin" size={16} />
                  ) : null}
                  <footer>
                    {t.status === "stopped" && <span>Stopped</span>}
                    {t.status === "interrupted" && <span>Interrupted</span>}
                    {t.latency !== undefined && (
                      <span>
                        <Timer size={13} /> First text in {t.latency.toFixed(2)}{" "}
                        s
                      </span>
                    )}
                    {t.status === "complete" && (
                      <span>
                        <Hash size={13} aria-hidden="true" />
                        {t.outputTokens == null
                          ? "Output usage unavailable"
                          : `${t.outputTokens} output ${t.outputTokens === 1 ? "token" : "tokens"}`}
                      </span>
                    )}
                    {t.status === "complete" &&
                      t.outputTokens != null &&
                      t.elapsed !== undefined &&
                      t.elapsed > 0 && (
                        <span>
                          <Gauge size={13} />{" "}
                          {(t.outputTokens / t.elapsed).toFixed(1)} tokens/s
                          end-to-end
                        </span>
                      )}
                  </footer>
                </div>
              </article>
            ))
          )}
          <div ref={end} />
        </div>
        <section className="bottom">
          {error && (
            <p role="alert" className="notice">
              {error}
            </p>
          )}
          {over && (
            <p role="alert" className="notice">
              {used?.toLocaleString()} / {deployment?.window.toLocaleString()}{" "}
              tokens used. This reply needs {REPLY_TOKENS} tokens available.
              Shorten your draft or start a new chat.
            </p>
          )}
          {!sending && counts?.input === input && counts.error && (
            <p role="status" className="notice">
              Count unavailable · {counts.error}{" "}
              <button
                onClick={() => {
                  setCounts(null);
                  setRetry((n) => n + 1);
                }}
              >
                Retry
              </button>
            </p>
          )}
          <div className="composer">
            {images.map((img, i) => (
              <button
                className="chip"
                key={i}
                onClick={() =>
                  setImages((prev) => prev.filter((_, idx) => idx !== i))
                }
              >
                {img.name}
                <X size={12} />
              </button>
            ))}
            <div className="entry">
              {deployment?.imageLimit ? (
                <label className="attach" title="Attach image">
                  <Plus size={16} />
                  <input
                    aria-label="Attach image"
                    type="file"
                    multiple
                    accept="image/png,image/jpeg"
                    disabled={reading || sending}
                    onChange={(e) => {
                      void attach(Array.from(e.target.files ?? []));
                      e.target.value = "";
                    }}
                  />
                </label>
              ) : null}
              <textarea
                rows={1}
                aria-label="Message"
                ref={composer}
                value={draft}
                placeholder="Write a message…"
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (
                    e.key === "Enter" &&
                    !e.shiftKey &&
                    !e.nativeEvent.isComposing
                  ) {
                    e.preventDefault();
                    void send();
                  }
                }}
              />
              <div className="tools">
                <span className="model" title={deployment.model}>
                  {deployment.model}
                </span>
                {sending ? (
                  <button
                    className="send"
                    aria-label="Stop"
                    title="Stop"
                    onClick={stop}
                  >
                    <CircleStop size={19} />
                  </button>
                ) : (
                  <button
                    className="send"
                    aria-label="Send"
                    title="Send"
                    disabled={!canSend}
                    onClick={() => void send()}
                  >
                    <ArrowUp size={19} />
                  </button>
                )}
              </div>
            </div>
          </div>
          <div className="foot">
            <span aria-label="Context usage">
              <Gauge size={13} />{" "}
              {typeof used === "number"
                ? used.toLocaleString()
                : used === null
                  ? "Count unavailable"
                  : "Counting…"}{" "}
              / {deployment.window.toLocaleString()} tokens
            </span>
            <span>Enter to send · Shift + Enter for a new line</span>
          </div>
        </section>
      </main>
    </div>
  );
}
