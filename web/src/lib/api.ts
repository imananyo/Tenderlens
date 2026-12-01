/** Thin typed API client. All business logic lives in the backend. */

const ACCESS = "tl_access";
const REFRESH = "tl_refresh";

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, detail: unknown) {
    super(typeof detail === "string" ? detail : (detail as { message?: string })?.message || `Request failed (${status})`);
    this.status = status;
    this.detail = detail;
  }
  get limitReached(): boolean {
    return this.status === 402;
  }
}

function store(): Storage | null {
  try {
    return typeof window !== "undefined" ? window.localStorage : null;
  } catch {
    return null;
  }
}

export const tokens = {
  get access() { return store()?.getItem(ACCESS) || null; },
  get refresh() { return store()?.getItem(REFRESH) || null; },
  set(a: string, r?: string) {
    try { store()?.setItem(ACCESS, a); if (r) store()?.setItem(REFRESH, r); } catch { /* ignore */ }
  },
  clear() {
    try { store()?.removeItem(ACCESS); store()?.removeItem(REFRESH); } catch { /* ignore */ }
  },
};

async function refreshToken(): Promise<boolean> {
  const r = tokens.refresh;
  if (!r) return false;
  const res = await fetch("/api/auth/refresh", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh_token: r }) });
  if (!res.ok) { tokens.clear(); return false; }
  const j = await res.json();
  tokens.set(j.access_token, j.refresh_token);
  return true;
}

type Opts = { method?: string; body?: unknown; form?: FormData; raw?: boolean; signal?: AbortSignal };

export async function api<T = any>(path: string, opts: Opts = {}, retried = false): Promise<T> {
  const headers: Record<string, string> = {};
  const a = tokens.access;
  if (a) headers.Authorization = `Bearer ${a}`;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(opts.body); }
  const res = await fetch(path, { method: opts.method || (body ? "POST" : "GET"), headers, body, signal: opts.signal });
  if (res.status === 401 && !retried && tokens.refresh) {
    if (await refreshToken()) return api<T>(path, opts, true);
  }
  if (!res.ok) {
    let detail: unknown = res.statusText;
    try { detail = (await res.json()).detail; } catch { /* not json */ }
    throw new ApiError(res.status, detail);
  }
  if (opts.raw) return res as unknown as T;
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

export async function download(path: string, body?: unknown, fallbackName = "download") {
  const res = await api<Response>(path, { method: body === undefined ? "GET" : "POST", body, raw: true });
  const blob = await res.blob();
  const cd = res.headers.get("content-disposition") || "";
  const m = /filename="?([^";]+)"?/.exec(cd);
  const url = URL.createObjectURL(blob);
  const el = document.createElement("a");
  el.href = url;
  el.download = m?.[1] || fallbackName;
  document.body.appendChild(el);
  el.click();
  el.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    const d = e.detail as any;
    if (Array.isArray(d)) return d.map((x) => x.msg).join("; ");
    if (d && typeof d === "object" && d.message) return d.message;
    if (typeof d === "string") return d;
    return e.message;
  }
  return (e as Error)?.message || "Something went wrong";
}
