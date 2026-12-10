import { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowUp,
  ArrowUpRight,
  Braces,
  Check,
  ChevronRight,
  CircleStop,
  Fingerprint,
  KeyRound,
  ListOrdered,
  LoaderCircle,
  MessageSquare,
  Paperclip,
  Plus,
  SlidersHorizontal,
  Terminal,
  X,
} from "lucide-react";
import {
  connect,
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

export function App() {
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
  async function unlock() {
    if (!key.trim() || connecting) return;
    setConnecting(true);
    setError("");
    const controller = new AbortController();
    current.current = controller;
    try {
      const result = await connect(key.trim(), controller.signal);
      if (!controller.signal.aborted) {
        setKey(key.trim());
        setDeployment(result);
        composer.current?.focus();
      }
    } catch (e) {
      if (!controller.signal.aborted) setError(diagnostic(e));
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
      await streamChat(key, input, controller.signal, (text) => {
        if (!controller.signal.aborted)
          update((t) => ({
            ...t,
            answer: t.answer + text,
            latency: t.latency ?? (performance.now() - start) / 1000,
          }));
      });
      if (!controller.signal.aborted)
        update((t) => ({ ...t, status: "complete" }));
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
  return (
    <div className="shell">
      <header className="top">
        <div className="bar">
          <span className="brand-icon">
            <Terminal size={19} />
          </span>
          <strong>Inference Gateway</strong>
          <ChevronRight size={14} />
          <span className="crumb">Console</span>
          <button
            className="new"
            disabled={!turns.length && !draft && !images.length}
            onClick={reset}
          >
            <Plus size={16} />
            New chat
          </button>
        </div>
      </header>
      <main>
        <section className="heading">
          <div>
            <h1>Model Test Chat</h1>
            <div className="model">
              <i className={deployment ? "online" : ""} />
              {deployment?.model ?? "No model connected"}
            </div>
          </div>
          <div
            className={"meter" + (over ? " warning" : "")}
            aria-label="Context usage"
          >
            <small>Context window</small>
            <strong>
              {!deployment
                ? "—"
                : used === undefined
                  ? "Counting…"
                  : used === null
                    ? "Count unavailable"
                    : used.toLocaleString()}{" "}
              <span>/ {deployment?.window.toLocaleString() ?? "—"} tokens</span>
            </strong>
            <progress
              value={typeof used === "number" ? used : 0}
              max={deployment?.window ?? 1}
            />
          </div>
        </section>
        {!deployment && (
          <form
            className="access"
            onSubmit={(e) => {
              e.preventDefault();
              void unlock();
            }}
          >
            <KeyRound size={17} />
            <label htmlFor="access">Gateway key</label>
            <input
              id="access"
              type="password"
              autoComplete="off"
              disabled={connecting}
              value={key}
              placeholder="Enter your bearer key"
              onChange={(e) => setKey(e.target.value)}
            />
            <button disabled={connecting || !key.trim()}>
              {connecting ? "Connecting…" : "Connect"}
              <ArrowUpRight size={14} />
            </button>
          </form>
        )}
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
              <div className="section-label">
                <span>Try a prompt</span>
                <hr />
              </div>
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
                    <ArrowUpRight className="card-arrow" size={16} />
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
                  <small>You</small>
                  <Markdown source={t.prompt} />
                  {t.images.map((img, i) => (
                    <img key={i} alt={img.name} src={img.url} />
                  ))}
                </div>
                <div className="answer">
                  <small>
                    <Terminal size={14} />
                    Model
                  </small>
                  {t.answer ? (
                    <Markdown source={t.answer} />
                  ) : t.status === "streaming" ? (
                    <LoaderCircle className="spin" size={16} />
                  ) : null}
                  <footer>
                    {t.status === "stopped"
                      ? "Stopped · "
                      : t.status === "interrupted"
                        ? "Interrupted · "
                        : ""}
                    {t.latency !== undefined
                      ? `First text in ${t.latency.toFixed(2)} s`
                      : ""}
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
            <textarea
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
              {deployment?.imageLimit ? (
                <label className="attach">
                  <Paperclip size={15} />
                  Attach image
                  <input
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
              ) : (
                <span className="text-mode">
                  <MessageSquare size={14} /> Text chat
                </span>
              )}
              {sending ? (
                <button className="send" onClick={stop}>
                  <CircleStop size={16} /> Stop
                </button>
              ) : (
                <button
                  className="send"
                  disabled={!canSend}
                  onClick={() => void send()}
                >
                  Send <ArrowUp size={16} />
                </button>
              )}
            </div>
          </div>
          <div className="foot">
            <span>
              <Activity size={13} />{" "}
              {sending
                ? "Streaming"
                : deployment
                  ? "Connected"
                  : "Disconnected"}
            </span>
            <span>
              Enter to send <b>·</b> Shift + Enter for a new line
            </span>
            {deployment && (
              <button
                onClick={() => {
                  reset();
                  setDeployment(null);
                  setKey("");
                }}
              >
                <Check size={12} /> Disconnect
              </button>
            )}
          </div>
        </section>
      </main>
    </div>
  );
}
