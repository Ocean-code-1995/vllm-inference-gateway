import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { X } from "lucide-react";
import {
  operator,
  scopes,
  type Account,
  type Key,
} from "./api/managementClient";
export function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog ref={ref} aria-label={title} onCancel={close}>
      <header>
        <h2>{title}</h2>
        <button aria-label="Close" onClick={close}>
          <X size={18} />
        </button>
      </header>
      {children}
    </dialog>
  );
}
type Invitation = {
  action: "invite";
  operation: string;
  minutes: number;
  recipient: string | null;
  key: Pick<Key, "name" | "account" | "models" | "days" | "scopes">;
};
export type Mutation =
  | Invitation
  | { action: "cancel"; id: string }
  | {
      action: Edit["action"];
      operation: string;
      subject: string;
      policy?: Omit<Account, "disabled">;
      key?: Invitation["key"];
    };
export type Edit = {
  action:
    "create" | "update" | "issue" | "edit" | "rotate" | "revoke" | "disable";
  key?: Key;
  account?: Account;
};
export const titles = {
  create: "Create service account",
  update: "Edit service account",
  issue: "Create API key",
  edit: "Edit permissions",
  rotate: "Rotate key",
  revoke: "Revoke key",
  disable: "Disable account",
};
export function Editor({
  edit,
  managed,
  available,
  accounts,
  save,
  close,
  error,
  busy,
}: {
  edit: Edit;
  managed: boolean;
  available: boolean;
  accounts: Account[];
  save: (value: Mutation) => void;
  close: () => void;
  error: string;
  busy: boolean;
}) {
  const { key, account, action } = edit;
  const [link, setLink] = useState(false);
  const isAccount = action === "create" || action === "update";
  const confirmation =
    action === "revoke" || action === "rotate" || action === "disable";
  const [selected, setSelected] = useState(
    key?.account ?? account?.account ?? accounts[0]?.account,
  );
  const parent = accounts.find((a) => a.account === selected);
  const [rights, setRights] = useState(
    key
      ? key.scopes.filter((scope) => parent?.scopes.includes(scope))
      : (account?.scopes ?? []),
  );
  const [models, setModels] = useState(
    key?.models.filter((model) => parent?.models.includes(model)) ?? [],
  );
  const [deployed, setDeployed] = useState<string | null>();
  const [lookupFailed, setLookupFailed] = useState(false);
  const [lookup, setLookup] = useState(0);
  const [aliases, setAliases] = useState(account?.models.join(", ") ?? "");
  useEffect(() => {
    if (confirmation) return;
    let active = true;
    void operator("model")
      .then(({ model }) => {
        if (active)
          setDeployed(typeof model === "string" && model.trim() ? model : null);
      })
      .catch(() => {
        if (active) {
          setDeployed(null);
          setLookupFailed(true);
        }
      });
    return () => {
      active = false;
    };
  }, [confirmation, lookup]);
  const accountModels = aliases.split(",").map((name) => name.trim());
  const refreshModels = (
    <button
      type="button"
      disabled={deployed === undefined}
      onClick={() => {
        setLookupFailed(false);
        setDeployed(undefined);
        setLookup((value) => value + 1);
      }}
    >
      Refresh
    </button>
  );
  const alreadyAllowed = !!deployed && accountModels.includes(deployed);
  const mismatch =
    deployed && !(isAccount ? accountModels : models).includes(deployed);
  const [op] = useState(() => crypto.randomUUID());
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const read = (k: string) => String(data.get(k) ?? "").trim();
    const limit = (k: string) => (read(k) ? Number(read(k)) : null);
    const base = {
      action,
      subject: key?.id ?? account?.account ?? "",
      operation: op,
    };
    if (confirmation) return save(base);
    if (isAccount)
      return save({
        ...base,
        policy: {
          account: read("account"),
          owner: read("owner"),
          models: accountModels,
          scopes: rights,
          rpm: limit("rpm"),
          daily: limit("daily"),
          concurrent: limit("concurrent"),
        },
      });
    const grants = {
      account: selected!,
      name: read("name"),
      days: key?.days ?? Number(read("days")),
      scopes: rights,
      models,
    };
    if (link)
      return save({
        action: "invite",
        key: grants,
        operation: op,
        minutes: Number(read("minutes")),
        recipient: managed ? read("recipient") : null,
      });
    save({ ...base, key: grants });
  }
  const toggle = (list: string[], item: string) =>
    list.includes(item) ? list.filter((x) => x !== item) : [...list, item];
  return (
    <Modal title={titles[action]} close={close}>
      <form onSubmit={submit}>
        {confirmation ? (
          <>
            <strong>{key?.name ?? account?.account}</strong>
            <code>
              {key?.id} {key?.account}
            </code>
            <p>
              {action === "rotate"
                ? "Verify the replacement before revoking the old key."
                : action === "revoke"
                  ? "Revocation is permanent. New requests will be blocked, but existing streams may finish. The key record remains available under Revoked."
                  : "This blocks new requests. Existing streams may finish."}
            </p>
          </>
        ) : (
          <>
            {isAccount ? (
              <>
                <label>
                  Account ID
                  <input
                    required
                    name="account"
                    readOnly={!!account}
                    defaultValue={account?.account}
                    pattern="[a-zA-Z0-9_\-]+"
                  />
                </label>
                <label>
                  Owner
                  <input name="owner" required defaultValue={account?.owner} />
                </label>
                <div className="deployment-picker">
                  <label htmlFor="deployed-model">Add a deployed model</label>
                  <select
                    id="deployed-model"
                    disabled={!deployed || alreadyAllowed}
                    value={alreadyAllowed ? deployed : ""}
                    onChange={() => {
                      if (deployed && !alreadyAllowed)
                        setAliases(
                          [...accountModels.filter(Boolean), deployed].join(
                            ", ",
                          ),
                        );
                    }}
                  >
                    <option value="" disabled>
                      {deployed === undefined
                        ? "Checking gateway…"
                        : deployed
                          ? "Select a model to add"
                          : lookupFailed
                            ? "Model lookup failed"
                            : "No ready model detected"}
                    </option>
                    {deployed && (
                      <option value={deployed}>
                        {deployed} · {alreadyAllowed ? "Added" : "Ready"}
                      </option>
                    )}
                  </select>
                  {refreshModels}
                </div>
                <label>
                  Allowed models, comma separated
                  <input
                    name="models"
                    required
                    value={aliases}
                    onChange={(event) => setAliases(event.target.value)}
                    placeholder="local-chat"
                    aria-describedby="model-hint"
                  />
                </label>
                <small id="model-hint">
                  Enter future model names manually or choose a running model
                  above.
                  {account &&
                    " Update each key that needs access after saving."}
                </small>
                <div className="limits">
                  {(
                    [
                      ["rpm", "Requests/min"],
                      ["concurrent", "Concurrent"],
                      ["daily", "Tokens/day"],
                    ] as const
                  ).map(([field, label]) => (
                    <label key={field}>
                      {label}
                      <input
                        type="number"
                        min="1"
                        name={field}
                        placeholder="Optional"
                        defaultValue={account?.[field] ?? ""}
                      />
                    </label>
                  ))}
                </div>
              </>
            ) : (
              <>
                <label>
                  Name
                  <input
                    name="name"
                    required
                    defaultValue={key?.name}
                    placeholder="Production assistant"
                  />
                </label>
                <label>
                  Service account
                  <select
                    disabled={!!key}
                    value={selected}
                    onChange={(e) => {
                      setSelected(e.target.value);
                      setRights([]);
                      setModels([]);
                    }}
                  >
                    {accounts.map((a) => (
                      <option key={a.account}>{a.account}</option>
                    ))}
                  </select>
                </label>
                {!key && (
                  <label>
                    Expires in days
                    <input
                      type="number"
                      required
                      min="1"
                      max="365"
                      name="days"
                      defaultValue="90"
                    />
                  </label>
                )}
                <div className="presets">
                  {["Read only", "Chat application", "Playground"].map(
                    (p, i) => (
                      <button
                        type="button"
                        key={p}
                        onClick={() =>
                          setRights(
                            scopes
                              .slice(0, i + 1)
                              .filter((s) => parent?.scopes.includes(s)),
                          )
                        }
                      >
                        {p}
                      </button>
                    ),
                  )}
                </div>
              </>
            )}
            {lookupFailed && (
              <p role="alert" className="notice">
                Could not check the running model. Refresh the list or sign in
                again. If this continues, restart the operator console.
              </p>
            )}
            {mismatch && (
              <p role="status" className="notice">
                The gateway is serving <strong>{deployed}</strong>.{" "}
                {isAccount
                  ? "Choose it in the dropdown above to add it to this account."
                  : !parent?.models.includes(deployed)
                    ? "This service account excludes that model. Cancel and open Service accounts → " +
                      selected +
                      " → Edit. Choose the model under Add a deployed model, save, then reopen this key form."
                    : "Select this model below to let the key use it."}{" "}
                You can still save access for a different deployment.
              </p>
            )}
            <fieldset>
              <legend>Permissions</legend>
              {scopes.map((s) => (
                <label key={s}>
                  <input
                    type="checkbox"
                    checked={rights.includes(s)}
                    disabled={!isAccount && !parent?.scopes.includes(s)}
                    onChange={() => setRights(toggle(rights, s))}
                  />
                  {s}
                </label>
              ))}
            </fieldset>
            {!isAccount && parent && (
              <>
                <fieldset>
                  <legend>Allowed models</legend>
                  {deployed && !parent.models.includes(deployed) && (
                    <label>
                      <input type="checkbox" disabled checked={false} />
                      {deployed}{" "}
                      <strong>· Ready · Blocked by {selected}</strong>
                    </label>
                  )}
                  {parent.models.map((m) => (
                    <label key={m}>
                      <input
                        type="checkbox"
                        checked={models.includes(m)}
                        onChange={() => setModels(toggle(models, m))}
                      />
                      {m}
                      {m === deployed && <strong> · Ready</strong>}
                    </label>
                  ))}
                  <div className="model-refresh">
                    <small>
                      {deployed === undefined
                        ? "Checking gateway…"
                        : deployed
                          ? "Models allowed by " +
                            selected +
                            " can be selected."
                          : lookupFailed
                            ? "Model lookup failed"
                            : "No ready model detected"}
                    </small>
                    {refreshModels}
                  </div>
                </fieldset>
                <small>
                  Account limits · {parent.rpm ?? "—"} requests/min ·{" "}
                  {parent.concurrent ?? "—"} concurrent · {parent.daily ?? "—"}{" "}
                  tokens/day
                </small>
                {action === "issue" && (
                  <>
                    <label>
                      Delivery method
                      <select
                        value={link ? "link" : "now"}
                        onChange={(e) => setLink(e.target.value === "link")}
                      >
                        <option value="now">Reveal immediately</option>
                        <option value="link" disabled={!available}>
                          One-time collection link
                        </option>
                      </select>
                    </label>
                    {!available && (
                      <small>
                        Configure GATEWAY_PUBLIC_BASE_URL and restart the
                        console to enable collection links.
                      </small>
                    )}
                    {link && (
                      <>
                        <label>
                          Link expires in
                          <select name="minutes" defaultValue="15">
                            {[1, 5, 15, 30, 60].map((m) => (
                              <option key={m} value={m}>
                                {m} {m === 1 ? "minute" : "minutes"}
                              </option>
                            ))}
                          </select>
                        </label>
                        {managed ? (
                          <label>
                            Recipient OIDC subject
                            <input name="recipient" required maxLength={255} />
                            <small>
                              Use the exact subject (sub) for this identity
                              provider and client.
                            </small>
                          </label>
                        ) : (
                          <small>
                            Local testing only. Anyone on this Mac with the link
                            can collect the key.
                          </small>
                        )}
                        <small>
                          The key lifetime starts at collection. Copy the link
                          before closing.
                        </small>
                      </>
                    )}
                  </>
                )}
              </>
            )}
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <footer>
          <button type="button" onClick={close}>
            Cancel
          </button>
          <button
            className="primary"
            disabled={
              busy ||
              (!confirmation &&
                (!rights.length || (!isAccount && !models.length)))
            }
          >
            {link
              ? "Create collection link"
              : action === "issue"
                ? "Create secret key"
                : titles[action]}
          </button>
        </footer>
      </form>
    </Modal>
  );
}
