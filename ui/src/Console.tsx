import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type MouseEvent,
} from "react";
import { Collections, LinkReceipt, Connection } from "./Handover";
import { KeyRound, Plus, ShieldCheck } from "lucide-react";
import {
  Editor,
  Modal,
  titles,
  type Edit,
  type Mutation,
} from "./CredentialEditor";
import { App } from "./App";
import {
  inventory,
  operator,
  SessionExpired,
  type Inventory,
  type Account,
  type Key,
} from "./api/managementClient";
import { Operations, pages } from "./Operations";
import "./console.css";

const home = "/console/",
  keysPath = home + "api-keys";
function status(k: Key, a?: Account) {
  if (k.revoked !== null) return "Revoked";
  if (a?.disabled) return "Disabled";
  const days = (k.expires - Date.now() / 1000) / 86400;
  return days <= 0 ? "Expired" : days <= 7 ? "Expiring" : "Active";
}
function date(n: number) {
  return new Date(n * 1000).toLocaleDateString();
}
export function Console() {
  const [path, setPath] = useState(location.pathname);
  const [data, setData] = useState<Inventory | null>(null);
  const [edit, setEdit] = useState<Edit | null>(null);
  const [secret, setSecret] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [receipt, setReceipt] = useState<{
    link: string;
    expires: number;
    details: string;
  } | null>(null);
  const [issued, setIssued] = useState("");
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("Not revoked");
  const [revokedName, setRevokedName] = useState("");
  const [chatSession, resetChat] = useState(0);
  const [stream, setStream] = useState(false);
  const epoch = useRef(0);
  const expiry = useRef<number>(0);
  function close() {
    epoch.current++;
    setEdit(null);
    setSecret("");
    setError("");
    setReceipt(null);
    setIssued("");
    setRevokedName("");
  }
  function clear() {
    close();
    setData(null);
    setFilter("Not revoked");
    setSearch("");
    clearTimeout(expiry.current);
  }
  async function refresh() {
    const ticket = epoch.current;
    try {
      const state = await inventory();
      if (ticket !== epoch.current) return;
      setData(state);
      clearTimeout(expiry.current);
      expiry.current = window.setTimeout(clear, state.expiresIn * 1000);
    } catch (e) {
      if (ticket !== epoch.current) return;
      if (e instanceof SessionExpired) clear();
      else setError("Could not load credentials. Please retry.");
    }
  }
  useEffect(() => {
    const channel = new BroadcastChannel("operator");
    channel.onmessage = () => {
      clear();
      resetChat((id) => id + 1);
    };
    function pop() {
      close();
      setPath(location.pathname);
    }
    function visible() {
      if (!document.hidden) void refresh();
    }
    window.addEventListener("popstate", pop);
    window.addEventListener("pagehide", clear);
    document.addEventListener("visibilitychange", visible);
    void refresh();
    return () => {
      channel.close();
      window.removeEventListener("popstate", pop);
      window.removeEventListener("pagehide", clear);
      document.removeEventListener("visibilitychange", visible);
      clearTimeout(expiry.current);
    };
  }, []);
  function nav(e: MouseEvent<HTMLAnchorElement>) {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0)
      return;
    e.preventDefault();
    close();
    history.pushState(null, "", e.currentTarget.href);
    setPath(location.pathname);
    void refresh();
  }
  async function save(change: Mutation) {
    if (!data || busy) return;
    const ticket = epoch.current;
    setBusy(true);
    setError("");
    try {
      const { action, ...values } = change;
      const result =
        change.action === "invite"
          ? await operator("invite", values, data.csrf)
          : change.action === "cancel"
            ? await operator("cancel", change.id, data.csrf)
            : await operator("change", change, data.csrf);
      if (ticket !== epoch.current) return;
      setEdit(null);
      setRevokedName(edit?.action === "revoke" ? (edit.key?.name ?? "") : "");
      if (
        change.action === "invite" &&
        typeof result.link === "string" &&
        typeof result.expires === "number"
      ) {
        const { key } = change;
        const details = [
          "Inference access approved for " + key.name,
          "Service account: " + key.account,
          "Base URL: " + data.endpoint,
          "Models: " + key.models.join(", "),
          "Permissions: " + key.scopes.join(", "),
          "Key validity after collection: " + key.days + " days",
          "Collect before " +
            new Date(result.expires * 1000).toISOString() +
            ". The one-time link is provided separately.",
        ].join("\n");
        setReceipt({ link: result.link, expires: result.expires, details });
      } else if (typeof result.secret === "string") {
        setSecret(result.secret);
        setIssued(String(result.id));
      } else if (["issue", "rotate"].includes(action))
        setError(
          "Already issued. Revoke and replace key " +
            String(result.id) +
            " if you lost its secret.",
        );
      await refresh();
    } catch (e) {
      if (e instanceof SessionExpired) clear();
      else
        setError(
          e instanceof Error ? e.message : "Check inventory before retrying.",
        );
    } finally {
      setBusy(false);
    }
  }
  async function login(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const password = new FormData(e.currentTarget).get("password");
    e.currentTarget.reset();
    try {
      await operator("login", password);
      setError("");
      await refresh();
    } catch {
      setError("Could not sign in. Check your operator credential.");
    }
  }
  const issuedKey = data?.keys.find((k) => k.id === issued);
  const writable = data && data.role !== "auditor";
  const active = data?.accounts.filter((a) => !a.disabled) ?? [];
  const items =
    data?.keys.filter((k) => {
      if (
        ![k.account, k.name, k.id]
          .join(" ")
          .toLowerCase()
          .includes(search.toLowerCase())
      )
        return false;
      if (filter === "Not revoked") return k.revoked === null;
      return (
        !filter ||
        status(
          k,
          data.accounts.find((a) => a.account === k.account),
        ) === filter
      );
    }) ?? [];
  return (
    <div className="operator">
      <nav aria-label="Console">
        <a
          href={home}
          onClick={nav}
          aria-current={path === home ? "page" : undefined}
        >
          Chat {stream ? "•" : ""}
        </a>
        {data && (
          <>
            <a
              href={keysPath}
              onClick={nav}
              aria-current={path === keysPath ? "page" : undefined}
            >
              API Keys
            </a>
            {Object.entries(pages)
              .filter(
                ([url]) => url !== "/console/audit" || data.role !== "access",
              )
              .map(([url, label]) => (
                <a
                  key={url}
                  href={url}
                  onClick={nav}
                  aria-current={path === url ? "page" : undefined}
                >
                  {label}
                </a>
              ))}
            <button
              onClick={async () => {
                try {
                  await operator("logout", {}, data.csrf);
                  const c = new BroadcastChannel("operator");
                  c.postMessage("logout");
                  c.close();
                  clear();
                  resetChat((id) => id + 1);
                } catch {
                  setError("Sign out failed. Retry.");
                }
              }}
            >
              Sign out
            </button>
          </>
        )}
        {!data && path === home && (
          <a href={keysPath} onClick={nav}>
            Operator sign-in
          </a>
        )}
      </nav>
      <div hidden={path !== home}>
        <App key={chatSession} managementAvailable onStream={setStream} />
      </div>
      {path !== home && (
        <main className="admin">
          {!data ? (
            document
              .querySelector("meta[name=operator-console]")
              ?.getAttribute("content") === "sso" ? (
              <section className="signin">
                <h1>Operator sign-in</h1>
                <a href="/manage/oidc/login">Sign in with your organization</a>
              </section>
            ) : (
              <form className="signin" onSubmit={login}>
                <ShieldCheck />
                <h1>Operator sign-in</h1>
                <label>
                  Operator credential
                  <input
                    name="password"
                    type="password"
                    autoComplete="off"
                    required
                  />
                </label>
                <button className="primary">Sign in</button>
              </form>
            )
          ) : path !== keysPath ? (
            <Operations key={path} path={path} data={data} refresh={refresh} />
          ) : (
            <>
              <header>
                <div>
                  <h1>API Keys</h1>
                  <p>Manage application credentials and model access.</p>
                </div>
                <button
                  className="primary"
                  disabled={!active.length || !writable}
                  onClick={() => setEdit({ action: "issue" })}
                >
                  <Plus size={16} />
                  Create API key
                </button>
              </header>
              <details open={!active.length}>
                <summary>Service accounts · {data.accounts.length}</summary>
                {data.accounts.map((a) => (
                  <div className="account" key={a.account}>
                    <b>{a.account}</b> {a.owner}{" "}
                    {!writable ? (
                      <span>
                        {a.models.join(", ")} ·{" "}
                        {a.disabled ? "Disabled" : "Read only"}
                      </span>
                    ) : a.disabled ? (
                      "Disabled"
                    ) : (
                      <>
                        <button
                          onClick={() =>
                            setEdit({ action: "update", account: a })
                          }
                        >
                          Edit
                        </button>
                        <button
                          onClick={() =>
                            setEdit({ action: "disable", account: a })
                          }
                        >
                          Disable
                        </button>
                      </>
                    )}
                  </div>
                ))}
                <button
                  disabled={!writable}
                  onClick={() => setEdit({ action: "create" })}
                >
                  Create service account
                </button>
              </details>
              {data.collections && (
                <Collections
                  items={data.collections}
                  cancel={
                    writable && !busy
                      ? (id) => void save({ action: "cancel", id })
                      : undefined
                  }
                />
              )}
              <div className="tools">
                <input
                  type="search"
                  aria-label="Search keys"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search name, account or ID"
                />
                <select
                  aria-label="Status"
                  value={filter}
                  onChange={(e) => {
                    setFilter(e.target.value);
                    setRevokedName("");
                  }}
                >
                  {[
                    "Not revoked",
                    "",
                    "Active",
                    "Expiring",
                    "Expired",
                    "Revoked",
                    "Disabled",
                  ].map((v) => (
                    <option key={v} value={v}>
                      {v || "All statuses"}
                    </option>
                  ))}
                </select>
                <button
                  onClick={() => {
                    setError("");
                    void refresh();
                  }}
                >
                  Refresh
                </button>
              </div>
              {revokedName && (
                <p role="status">
                  Revoked <strong>{revokedName}</strong>. New requests with this
                  key are blocked.
                </p>
              )}
              {!items.length &&
                (!data.keys.length ? (
                  <p>No keys yet. Create an account and issue its first key.</p>
                ) : filter === "Not revoked" && !search ? (
                  <p>
                    All keys have been revoked.{" "}
                    <button
                      onClick={() => {
                        setFilter("Revoked");
                        setRevokedName("");
                      }}
                    >
                      View revoked keys
                    </button>
                  </p>
                ) : (
                  <p>No keys match this search and status.</p>
                ))}
              {items.map((k) => {
                const a = data.accounts.find((a) => a.account === k.account),
                  state = status(k, a),
                  u = data.usage?.find((u) => u.credential === k.id);
                return (
                  <details key={k.id}>
                    <summary>
                      <KeyRound size={16} /> <strong>{k.name}</strong> ·{" "}
                      {k.account} · <code>{k.id.slice(0, 8)}…</code>{" "}
                      <span>{state}</span>
                    </summary>
                    <p>
                      <code>{k.id}</code> ·{" "}
                      {k.revoked !== null
                        ? "Revoked " + date(k.revoked)
                        : "Expires " + date(k.expires)}{" "}
                      · Last generation{" "}
                      {data.usage === null
                        ? "unavailable"
                        : u
                          ? date(u.last_used)
                          : "none"}
                    </p>
                    <p>
                      {k.scopes
                        .filter((s) => a?.scopes.includes(s))
                        .join(" · ")}{" "}
                      /{" "}
                      {k.models.filter((m) => a?.models.includes(m)).join(", ")}
                    </p>
                    {u && (
                      <p>
                        {u.charged} tokens charged today · {u.provisional}{" "}
                        provisional requests
                      </p>
                    )}
                    {data.endpoint &&
                      ["Active", "Expiring"].includes(state) && (
                        <details>
                          <summary>Connection details</summary>
                          <Connection
                            endpoint={data.endpoint}
                            models={k.models.filter((m) =>
                              a?.models.includes(m),
                            )}
                            scopes={k.scopes.filter((m) =>
                              a?.scopes.includes(m),
                            )}
                          />
                        </details>
                      )}
                    {writable &&
                      ["Active", "Expiring"].includes(state) &&
                      (["edit", "rotate", "revoke"] as const).map((action) => (
                        <button
                          key={action}
                          onClick={() => setEdit({ action, key: k })}
                        >
                          {titles[action]}
                        </button>
                      ))}
                  </details>
                );
              })}
              {edit && (
                <Editor
                  edit={edit}
                  managed={!!data.managed}
                  available={!!data.endpoint && !!data.collections}
                  accounts={active}
                  close={close}
                  save={save}
                  error={error}
                  busy={busy}
                />
              )}
              {receipt && (
                <Modal title="Collection link created" close={close}>
                  <LinkReceipt {...receipt} />
                  <footer>
                    <button className="primary" onClick={close}>
                      Done
                    </button>
                  </footer>
                </Modal>
              )}
              {secret && (
                <Modal title="API key created" close={close}>
                  <p>Save this secret now. It cannot be shown again.</p>
                  <Connection
                    secret={secret}
                    endpoint={data.endpoint}
                    models={issuedKey?.models ?? []}
                    scopes={issuedKey?.scopes ?? []}
                  />
                  <footer>
                    <button className="primary" onClick={close}>
                      Done
                    </button>
                  </footer>
                </Modal>
              )}
            </>
          )}
          {error && !edit && <p role="alert">{error}</p>}
        </main>
      )}
    </div>
  );
}
