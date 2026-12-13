import { useEffect, useState } from "react";
import { operator, type Inventory } from "./api/managementClient";

export const pages: Record<string, string> = {
  "/console/overview": "Overview",
  "/console/models": "Deployments",
  "/console/usage": "Usage",
  "/console/audit": "Audit log",
  "/console/settings": "Settings",
};

function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value))
    throw new Error("Invalid operator response.");
  return value as Record<string, unknown>;
}
function rows(value: unknown) {
  if (!Array.isArray(value)) throw new Error("Invalid operator records.");
  return value.map(object);
}
function display(value: unknown) {
  if (typeof value !== "string" && typeof value !== "number")
    throw new Error("Invalid operator field.");
  return String(value);
}
function Usage({ data }: { data: Inventory }) {
  if (!data.usage)
    return (
      <p role="alert">
        Usage ledger unavailable. Check storage before changing limits.
      </p>
    );
  return (
    <>
      <p>
        Generation attempts and charged tokens since midnight UTC. Provisional
        requests include prior days.
      </p>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              {[
                "Service account",
                "Requests",
                "Charged",
                "Daily budget",
                "Provisional",
              ].map((label) => (
                <th key={label}>{label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.accounts.map((a) => {
              const usage =
                data.usage?.filter((u) => u.account === a.account) ?? [];
              return (
                <tr key={a.account}>
                  <td>{a.account}</td>
                  <td>{usage.reduce((n, u) => n + u.requests, 0)}</td>
                  <td>{usage.reduce((n, u) => n + u.charged, 0)}</td>
                  <td>{a.daily ?? "No limit"}</td>
                  <td>{usage.reduce((n, u) => n + u.provisional, 0)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p>Expand a key under API Keys for its individual charges.</p>
    </>
  );
}

export function Operations({
  path,
  data,
  refresh,
}: {
  path: string;
  data: Inventory;
  refresh: () => Promise<void>;
}) {
  const [stamp, setStamp] = useState(0);
  const [body, setBody] = useState<React.ReactNode>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [operation, setOperation] = useState(() => crypto.randomUUID());
  useEffect(() => {
    let current = true;
    let timer: number | undefined;
    async function launch(name: string, digest: string, model: string) {
      if (
        !window.confirm(
          "Deploy " +
            name +
            " as " +
            model +
            "? Existing grants follow this name. Review the revision and drain traffic before replacement.",
        )
      )
        return;
      setBusy(true);
      setError("");
      try {
        await operator("deployments", { name, digest, operation }, data.csrf);
        setOperation(crypto.randomUUID());
        setStamp((n) => n + 1);
      } catch (e) {
        setError(
          e instanceof Error
            ? e.message
            : "Deployment failed. Check host logs.",
        );
      } finally {
        setBusy(false);
      }
    }
    async function load() {
      if (path === "/console/usage") return <Usage data={data} />;
      if (path === "/console/audit") {
        if (data.role === "access")
          return (
            <p>Audit review requires a platform administrator or auditor.</p>
          );
        const events = rows((await operator("audit")).events);
        return (
          <>
            <p>Latest 100 recorded events. Times are local to this browser.</p>
            {!events.length && <p>No events recorded yet.</p>}
            {events.map((e) => (
              <details key={display(e.id)}>
                <summary>
                  {new Date(Number(display(e.at)) * 1000).toLocaleString()} ·{" "}
                  {display(e.action)} · {display(e.subject)}{" "}
                  <span>{display(e.result)}</span>
                </summary>
                <p>{display(e.actor)}</p>
                <pre>{JSON.stringify(object(e.details), null, 2)}</pre>
              </details>
            ))}
          </>
        );
      }
      if (path === "/console/settings") {
        const s = await operator("settings");
        return (
          <>
            <p>
              Operator sign-in · {display(s.mode)}. Configured gateway policy
              for the next launch.
            </p>
            <pre>{JSON.stringify(object(s.policy), null, 2)}</pre>
          </>
        );
      }
      const s = await operator("status");
      const status = (
        <div className="ops-grid">
          <article>
            Gateway and model<strong>{display(s.status)}</strong>
            {s.model ? display(s.model) : "No ready model reported"}
          </article>
          <article>
            Generation access
            <strong>
              {!s.model
                ? "Pending readiness"
                : s.access === true
                  ? "Configured"
                  : "No matching key"}
            </strong>
            {s.model && !s.access
              ? "Issue a key for this model in API Keys."
              : "Verify the application with a test request."}
          </article>
        </div>
      );
      if (path === "/console/models") {
        const d = await operator("deployments");
        const profiles = rows(d.profiles);
        const last = d.last ? object(d.last) : null;
        const job = d.job ? object(d.job) : null;
        if (current && job?.state === "running")
          timer = window.setTimeout(() => setStamp((n) => n + 1), 4000);
        return (
          <>
            {status}
            {job && (
              <p role="status">
                Last deployment · {display(job.profile)} · {display(job.state)}{" "}
                · {display(job.id)}
                {["interrupted", "failed"].includes(String(job.state)) &&
                  " · Check host logs and readiness before retrying."}
              </p>
            )}
            {last && (
              <article>
                Last successful host launch ·{" "}
                {new Date(Number(display(last.at)) * 1000).toLocaleString()}
                <strong>
                  {display(last.model)} · {display(last.target)}
                </strong>
                <span>
                  {display(last.checkpoint)} · {display(last.revision)}
                </span>
                <span>
                  {display(last.inputs)} · {display(last.context)} context
                  tokens
                </span>
                {last.model !== s.model && (
                  <p className="notice">
                    The live probe does not confirm this saved model. Check the
                    gateway before granting access.
                  </p>
                )}
              </article>
            )}
            <h2>Approved profiles</h2>
            {!profiles.length && (
              <p>
                Deployments are managed on the host. No console profiles are
                enabled.
              </p>
            )}
            {profiles.map((p) => (
              <article key={display(p.name)}>
                <strong>
                  {display(p.name)} · {display(p.model)}
                </strong>
                {display(p.checkpoint)} · {display(p.revision)}
                {data.role === "platform" && (
                  <button
                    disabled={busy || job?.state === "running"}
                    onClick={() =>
                      void launch(
                        display(p.name),
                        display(p.digest),
                        display(p.model),
                      )
                    }
                  >
                    Deploy profile
                  </button>
                )}
              </article>
            ))}
          </>
        );
      }
      const expiry = data.keys.filter(
        (k) =>
          !k.revoked &&
          k.expires > Date.now() / 1000 &&
          k.expires <= Date.now() / 1000 + 7 * 86400,
      );
      return (
        <>
          {status}
          <h2>Expiring in the next 7 days</h2>
          {!expiry.length && <p>No upcoming key expirations.</p>}
          {expiry.map((k) => (
            <p key={k.id}>
              {k.account} · {k.name} ·{" "}
              {new Date(k.expires * 1000).toLocaleString()}
            </p>
          ))}
        </>
      );
    }
    load()
      .then((result) => {
        if (current) setBody(result);
      })
      .catch((e) => {
        if (current) {
          setBody(null);
          setError(
            e instanceof Error ? e.message : "Unable to load operator data.",
          );
        }
      });
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [path, data, stamp, operation, busy]);
  return (
    <section className="operations">
      <header>
        <div>
          <h1>{pages[path]}</h1>
          <p>
            {data.actor} · {data.role}
          </p>
        </div>
        <button
          onClick={() => {
            setError("");
            void refresh();
          }}
        >
          Refresh
        </button>
      </header>
      {error && <p role="alert">{error}</p>}
      {body ?? (!error && "Loading…")}
    </section>
  );
}
