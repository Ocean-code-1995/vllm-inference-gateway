export const scopes = [
  "models:read",
  "inference:generate",
  "inference:tokenize",
];
export type Grants = { account: string; models: string[]; scopes: string[] };
export type Account = Grants & {
  owner: string;
  disabled: boolean;
  rpm: number | null;
  concurrent: number | null;
  daily: number | null;
};
export type Key = Grants & {
  id: string;
  name: string;
  days: number;
  created: number;
  expires: number;
  revoked: number | null;
};
type Usage = {
  account: string;
  requests: number;
  credential: string;
  last_used: number;
  charged: number;
  provisional: number;
};
export type Inventory = {
  collections?: Collection[];
  managed?: boolean;
  actor: string;
  role: "platform" | "access" | "auditor";
  endpoint?: string | null;
  csrf: string;
  expiresIn: number;
  accounts: Account[];
  keys: Key[];
  usage: Usage[] | null;
};
function record(v: unknown): v is Record<string, unknown> {
  return !!v && typeof v === "object" && !Array.isArray(v);
}
function strings(v: unknown) {
  return Array.isArray(v) && v.every((item) => typeof item === "string");
}
function grants(v: unknown): v is Record<string, unknown> {
  return (
    record(v) &&
    typeof v.account === "string" &&
    strings(v.scopes) &&
    strings(v.models)
  );
}
function number(v: unknown) {
  return typeof v === "number" && Number.isSafeInteger(v);
}
function valid(v: unknown): v is Inventory {
  return (
    record(v) &&
    (v.endpoint == null || typeof v.endpoint === "string") &&
    (v.collections === undefined ||
      (Array.isArray(v.collections) && v.collections.every(isCollection))) &&
    (v.managed === undefined || typeof v.managed === "boolean") &&
    typeof v.actor === "string" &&
    (v.role === "platform" || v.role === "access" || v.role === "auditor") &&
    typeof v.csrf === "string" &&
    number(v.expiresIn) &&
    Array.isArray(v.accounts) &&
    v.accounts.every(
      (a) =>
        grants(a) &&
        typeof a.owner === "string" &&
        typeof a.disabled === "boolean" &&
        [a.rpm, a.concurrent, a.daily].every((n) => n === null || number(n)),
    ) &&
    Array.isArray(v.keys) &&
    v.keys.every(
      (k) =>
        grants(k) &&
        typeof k.name === "string" &&
        typeof k.id === "string" &&
        [k.created, k.expires, k.days].every(number) &&
        (k.revoked === null || number(k.revoked)),
    ) &&
    (v.usage === null ||
      (Array.isArray(v.usage) &&
        v.usage.every(
          (u) =>
            record(u) &&
            typeof u.account === "string" &&
            number(u.requests) &&
            typeof u.credential === "string" &&
            [u.last_used, u.charged, u.provisional].every(number),
        )))
  );
}
export class SessionExpired extends Error {}
export async function operator(
  path:
    | "invite"
    | "cancel"
    | "login"
    | "logout"
    | "model"
    | "inventory"
    | "change"
    | "audit"
    | "status"
    | "settings"
    | "deployments",
  body?: unknown,
  csrf = "",
) {
  const response = await fetch("/manage/" + path, {
    cache: "no-store",
    method: body === undefined ? "GET" : "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  if (response.status === 401)
    throw new SessionExpired("Operator sign-in required.");
  if (!response.ok)
    throw new Error(
      response.status === 403
        ? "Your role does not allow this action."
        : response.status === 400
          ? "Check grants, names and identifiers."
          : "Management unavailable. Retry after checking the service.",
    );
  const data: unknown = response.status === 204 ? {} : await response.json();
  if (!record(data)) throw new Error("Invalid management response.");
  return data;
}
export async function inventory() {
  const value = await operator("inventory");
  if (!valid(value)) throw new Error("Invalid inventory.");
  return value;
}

export type Collection = {
  id: string;
  account: string;
  name: string;
  status: "pending" | "cancelled" | "expired" | "collected";
  created: number;
  expires: number;
  finished: number | null;
  credential: string | null;
  recipient: string | null;
};
function isCollection(c: unknown): c is Collection {
  return (
    record(c) &&
    typeof c.id === "string" &&
    typeof c.account === "string" &&
    typeof c.name === "string" &&
    typeof c.status === "string" &&
    ["pending", "cancelled", "expired", "collected"].includes(c.status) &&
    number(c.created) &&
    number(c.expires) &&
    (c.finished === null || number(c.finished)) &&
    (c.credential === null || typeof c.credential === "string") &&
    (c.recipient === null || typeof c.recipient === "string")
  );
}
export type Preview = {
  collection: string;
  endpoint: string;
  expires: number;
  key: Grants & { name: string; days: number };
  daily: number | null;
  rpm: number | null;
  concurrent: number | null;
};
export async function exchange(
  token: string,
  signal: AbortSignal,
  collection?: string,
): Promise<Preview & { secret?: string }> {
  const response = await fetch(
    collection ? "/collect/claim" : "/collect/preview",
    {
      method: "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, collection }),
      signal,
    },
  );
  if (!response.ok)
    throw new Error(
      response.status === 429
        ? "Too many attempts. Wait a minute and reopen the link."
        : response.status === 404
          ? "The link has expired, was cancelled or used, or belongs to another recipient."
          : "The service could not confirm access. Contact your administrator.",
    );
  const v: unknown = await response.json();
  if (
    record(v) &&
    !collection &&
    typeof v.login === "string" &&
    v.login.startsWith("https://")
  ) {
    location.replace(v.login);
    return new Promise(() => {});
  }
  if (
    !record(v) ||
    typeof v.collection !== "string" ||
    typeof v.endpoint !== "string" ||
    !number(v.expires) ||
    !grants(v.key) ||
    typeof v.key.name !== "string" ||
    !number(v.key.days) ||
    ![v.daily, v.rpm, v.concurrent].every((n) => n === null || number(n)) ||
    (collection
      ? v.collection !== collection || typeof v.secret !== "string"
      : v.secret !== undefined)
  )
    throw new Error("Invalid collection response.");
  return v as Preview & { secret?: string };
}
