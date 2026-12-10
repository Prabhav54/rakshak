// Data access. Read-only data comes from the live API when it answers within a few seconds,
// otherwise from the snapshot bundled with the site (public/snapshot), so the dashboard never
// shows a blank page. Live-only features (agent, rule compiler) fall back to cached answers.

export const API = (process.env.NEXT_PUBLIC_API_URL || "").replace(/\/$/, "");
const TIMEOUT_MS = 4000;

type Listener = (live: boolean) => void;
let apiLive: boolean | null = null;
const listeners = new Set<Listener>();

export function onStatus(fn: Listener) {
  listeners.add(fn);
  if (apiLive !== null) fn(apiLive);
  return () => {
    listeners.delete(fn);
  };
}

function setLive(v: boolean) {
  if (apiLive === v) return;
  apiLive = v;
  listeners.forEach((fn) => fn(v));
}

async function withTimeout(url: string, init?: RequestInit, ms = TIMEOUT_MS) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), ms);
  try {
    return await fetch(url, { ...init, signal: ctrl.signal });
  } finally {
    clearTimeout(t);
  }
}

let retry: ReturnType<typeof setTimeout> | null = null;

/** The status badge follows this health check only. While the API is unreachable it is re-checked
 *  every 30 s, so a cold start or one slow request doesn't leave the page marked offline. */
export async function checkHealth(): Promise<boolean> {
  if (!API) {
    setLive(false);
    return false;
  }
  let ok = false;
  try {
    const r = await withTimeout(`${API}/api/health`, undefined, 10000);
    ok = r.ok;
  } catch {}
  setLive(ok);
  if (retry) clearTimeout(retry);
  retry = ok ? null : setTimeout(checkHealth, 30000);
  return ok;
}

const memo = new Map<string, Promise<unknown>>();

/** GET `apiPath` from the API, falling back to `/snapshot/<snapshotPath>`. Results are memoised. */
export function getData<T>(apiPath: string, snapshotPath: string): Promise<T> {
  const key = apiPath + "|" + snapshotPath;
  if (!memo.has(key)) {
    const p = (async () => {
      // Same data either way: the snapshot is built from the same files the API serves.
      if (API && apiLive !== false) {
        try {
          const r = await withTimeout(`${API}${apiPath}`);
          if (r.ok) return (await r.json()) as T;
        } catch {}
      }
      const r = await fetch(`/snapshot/${snapshotPath}`);
      if (!r.ok) throw new Error(`missing snapshot ${snapshotPath}`);
      return (await r.json()) as T;
    })();
    p.catch(() => memo.delete(key));
    memo.set(key, p);
  }
  return memo.get(key) as Promise<T>;
}

/** Live-only call (POST or GET). Throws a readable Error when the API is not reachable. */
export async function live<T>(path: string, body?: unknown, ms = 90000): Promise<T> {
  if (!API) throw new Error("The live API is not configured for this deployment.");
  let r: Response;
  try {
    r = await withTimeout(
      `${API}${path}`,
      body === undefined
        ? undefined
        : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) },
      ms,
    );
  } catch {
    checkHealth();
    throw new Error("The live API did not answer (it may be waking up). Cached answers below still work.");
  }
  setLive(true);
  if (!r.ok) {
    let detail = `Request failed (${r.status}).`;
    try {
      const j = await r.json();
      if (j.detail) detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {}
    throw new Error(detail);
  }
  return (await r.json()) as T;
}

export function mediaUrl(path?: string | null) {
  if (!path) return null;
  return `/snapshot${path}`; // video frames are bundled with the site
}
