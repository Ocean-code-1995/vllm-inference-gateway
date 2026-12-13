import { useEffect, useRef, useState } from "react";
import { Copy, KeyRound, ShieldCheck, Clock, Eye, EyeOff } from "lucide-react";
import {
  exchange,
  type Collection,
  type Preview,
} from "./api/managementClient";
import "./handover.css";

export function CopyValue({ value, label }: { value: string; label: string }) {
  const [state, set] = useState("");
  useEffect(() => {
    set("");
  }, [value]);
  return (
    <button
      type="button"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value);
          set("Copied");
        } catch {
          set("Select and copy manually");
        }
      }}
    >
      <Copy size={15} />
      {state || label}
    </button>
  );
}

function useClock() {
  const [now, set] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const id = setInterval(() => set(Date.now() / 1000), 1000);
    return () => clearInterval(id);
  }, []);
  return now;
}
function remaining(seconds: number) {
  const n = Math.max(0, Math.ceil(seconds));
  return Math.floor(n / 60) + ":" + String(n % 60).padStart(2, "0");
}

export function LinkReceipt({
  link,
  details,
  expires,
}: {
  link: string;
  details: string;
  expires: number;
}) {
  const now = useClock();
  if (now >= expires)
    return (
      <p>Collection window ended. Refresh the list to check its status.</p>
    );
  return (
    <>
      <p>
        Copy this link now. Only share it with the intended recipient through an
        approved channel.
      </p>
      <input
        aria-label="Collection link"
        readOnly
        value={link}
        onFocus={(e) => e.target.select()}
      />
      <p>Single use · Expires in {remaining(expires - now)}</p>
      <div className="presets">
        <CopyValue label="Copy link" value={link} />
        <CopyValue label="Copy handover details" value={details} />
      </div>
      <small>
        Handover details exclude the link and secret. The link cannot be shown
        again after you close this window.
      </small>
    </>
  );
}

export function Collections({
  items,
  cancel,
}: {
  items: Collection[];
  cancel?: ((id: string) => void) | undefined;
}) {
  const now = useClock();
  const pending = items.filter(
    (c) => c.status === "pending" && c.expires > now,
  );
  const past = items.filter((c) => c.status !== "pending" || c.expires <= now);
  return (
    <>
      {pending.length > 0 && (
        <section className="pending">
          <strong>Pending collections · {pending.length}</strong>
          {pending.map((c) => (
            <div key={c.id} className="account">
              <b>{c.name}</b> {c.account} {c.recipient}{" "}
              <small>Expires in {remaining(c.expires - now)}</small>
              {cancel && (
                <button onClick={() => cancel(c.id)}>Cancel link</button>
              )}
            </div>
          ))}
        </section>
      )}
      {past.length > 0 && (
        <details>
          <summary>Collection history · {past.length}</summary>
          {past.map((c) => (
            <div className="history" key={c.id}>
              <b>{c.name}</b> · {c.account} ·{" "}
              {c.status === "pending" ? "expired" : c.status}
              <small>
                Created {new Date(c.created * 1000).toLocaleString()} · Closed{" "}
                {new Date((c.finished ?? c.expires) * 1000).toLocaleString()}
              </small>
              {c.recipient && <small>Recipient {c.recipient}</small>}
              {c.credential && <code>Key {c.credential}</code>}
            </div>
          ))}
        </details>
      )}
    </>
  );
}

export function Connection({
  endpoint,
  models,
  scopes,
  secret,
}: {
  endpoint: string | null | undefined;
  models: string[];
  scopes: string[];
  secret?: string | undefined;
}) {
  const [visible, show] = useState(false);
  const [selected, select] = useState("");
  const model = models.includes(selected) ? selected : (models[0] ?? "");
  const [language, choose] = useState("Python");
  const env =
    "OPENAI_BASE_URL=" +
    endpoint +
    "\nOPENAI_MODEL=" +
    model +
    "\nOPENAI_API_KEY=<provided-separately>";
  const generate = scopes.includes("inference:generate");
  const examples: Record<string, string> = {
    Python:
      'import os\nfrom openai import OpenAI\n\nclient = OpenAI(base_url=os.environ["OPENAI_BASE_URL"], api_key=os.environ["OPENAI_API_KEY"])\nprint(client.chat.completions.create(\n    model=os.environ["OPENAI_MODEL"],\n    messages=[{"role":"user","content":"Hello"}],\n    max_tokens=64,\n))',
    TypeScript:
      'import OpenAI from "openai";\nconst client = new OpenAI({ baseURL: process.env.OPENAI_BASE_URL!, apiKey: process.env.OPENAI_API_KEY! });\nconsole.log(await client.chat.completions.create({\n  model: process.env.OPENAI_MODEL!,\n  messages: [{role:"user", content:"Hello"}],\n  max_tokens:64\n}));',
    cURL:
      'printf "Authorization: Bearer %s\\n" "$OPENAI_API_KEY" | curl -fsS -H @- "$OPENAI_BASE_URL/chat/completions" -H "Content-Type: application/json" -d \'{"model":"' +
      model +
      '","messages":[{"role":"user","content":"Hello"}],"max_tokens":64}\'',
    ".env": env,
  };
  const example = generate ? examples[language]! : env;
  return (
    <section className="connection">
      {secret && (
        <>
          <b>API key</b>
          <div className="copyline">
            <input
              aria-label="New secret"
              readOnly
              autoComplete="off"
              type={visible ? "text" : "password"}
              value={secret}
              onFocus={(e) => e.target.select()}
            />
            <button
              aria-label={visible ? "Hide" : "Reveal"}
              onClick={() => show(!visible)}
            >
              {visible ? <EyeOff size={16} /> : <Eye size={16} />}
            </button>
            <CopyValue label="Copy key" value={secret} />
          </div>
        </>
      )}
      {!model ? (
        <small>
          No active model grant available. Refresh the account to check access.
        </small>
      ) : !endpoint ? (
        <p>Ask the operator for the consumer API endpoint.</p>
      ) : (
        <>
          <b>Base URL</b>
          <div className="copyline">
            <code>{endpoint}</code>
            <CopyValue value={endpoint} label="Copy URL" />
          </div>
          <b>Model</b>
          <div className="copyline">
            {models.length > 1 ? (
              <select
                aria-label="Example model"
                value={model}
                onChange={(e) => select(e.target.value)}
              >
                {models.map((m) => (
                  <option key={m}>{m}</option>
                ))}
              </select>
            ) : (
              <code>{model}</code>
            )}
            <CopyValue value={model} label="Copy model" />
          </div>
          <CopyValue value={env} label="Copy connection details" />
          <small>
            Includes a placeholder for the key. Set the environment variables
            before running an example.
          </small>
          {generate && (
            <div className="presets">
              {Object.keys(examples).map((l) => (
                <button
                  key={l}
                  aria-pressed={l === language}
                  onClick={() => choose(l)}
                >
                  {l}
                </button>
              ))}
            </div>
          )}
          <pre>{example}</pre>
          <CopyValue value={example} label="Copy example" />
        </>
      )}
    </section>
  );
}

export function CollectionPage({
  fragment,
}: {
  fragment: { current: string };
}) {
  const [data, set] = useState<Preview & { secret?: string }>();
  const [error, fail] = useState("");
  const [busy, wait] = useState(false);
  const [deadline, until] = useState(0);
  const now = useClock();
  const controller = useRef(new AbortController());
  function finish() {
    controller.current.abort();
    fragment.current = "";
    set(undefined);
    fail(
      "The secret has been cleared. Ask your administrator for a replacement if you did not save it.",
    );
    until(0);
  }
  useEffect(() => {
    document.title = "Collect API key · Inference Gateway";
    const signal = controller.current.signal;
    void exchange(fragment.current, signal)
      .then((v) => {
        if (!signal.aborted) set(v);
      })
      .catch((e) => {
        if (!signal.aborted) {
          fragment.current = "";
          fail(e instanceof Error ? e.message : "Unable to open link.");
        }
      });
    window.addEventListener("pagehide", finish);
    return () => {
      window.removeEventListener("pagehide", finish);
      controller.current.abort();
    };
  }, []);
  useEffect(() => {
    if (!deadline) return;
    const check = () => {
      if (Date.now() / 1000 >= deadline) finish();
    };
    const timer = setTimeout(finish, Math.max(0, deadline * 1000 - Date.now()));
    document.addEventListener("visibilitychange", check);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", check);
    };
  }, [deadline]);
  async function claim() {
    if (!data || busy) return;
    wait(true);
    try {
      const signal = controller.current.signal;
      const result = await exchange(fragment.current, signal, data.collection);
      if (signal.aborted) return;
      set(result);
      until(Date.now() / 1000 + 120);
    } catch {
      set(undefined);
      fail(
        "Collection could not be confirmed. Ask your administrator to check the issued keys and revoke any undelivered key before replacing it.",
      );
    } finally {
      fragment.current = "";
      wait(false);
    }
  }
  const expired = data && !data.secret && now >= data.expires;
  return (
    <main className="admin recipient">
      <header>
        <KeyRound size={20} /> Inference Gateway
      </header>
      <article>
        {error || expired ? (
          <>
            <h1>
              {error.startsWith("The secret")
                ? "Collection closed"
                : "Collection unavailable"}
            </h1>
            <p role="status">
              {error ||
                "This link has expired. Ask the administrator for a new one."}
            </p>
          </>
        ) : !data ? (
          <p role="status">Checking your access…</p>
        ) : data.secret ? (
          <>
            <h1>API key collected</h1>
            <p>
              Save the key in approved secret storage. You cannot retrieve it
              again.
            </p>
            <div className="countdown">
              <Clock size={16} /> Secret clears in {remaining(deadline - now)}{" "}
              <button onClick={finish}>Finish</button>
            </div>
            <Connection
              endpoint={data.endpoint}
              models={data.key.models}
              scopes={data.key.scopes}
              secret={data.secret}
            />
          </>
        ) : (
          <>
            <ShieldCheck size={38} />
            <h1>Your access is ready</h1>
            <dl>
              {Object.entries({
                "Key name": data.key.name,
                "Service account": data.key.account,
                Models: data.key.models.join(", "),
                "Key validity": data.key.days + " days",
                "Daily account budget":
                  data.daily?.toLocaleString() ?? "No account limit",
                "Requests per minute": data.rpm ?? "Default limits",
                "Concurrent requests": data.concurrent ?? "Default limits",
                Permissions: data.key.scopes.join(", "),
              }).map(([label, value]) => (
                <div key={label}>
                  <dt>{label}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
            <p>
              <Clock size={15} /> Expires in {remaining(data.expires - now)}
            </p>
            <button className="primary" disabled={busy} onClick={claim}>
              {busy ? "Collecting…" : "Collect API key"}
            </button>
            <p>
              You can collect this key once. Have your secret manager ready.
            </p>
          </>
        )}
      </article>
    </main>
  );
}
