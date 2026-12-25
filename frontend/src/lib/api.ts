import type { TokenResponse } from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number, readonly code: string, message: string,
    readonly details?: unknown, readonly requestId?: string,
  ) { super(message); }
}

const BASE = "/api/v1";
// The access token lives in memory only. The refresh token is an HttpOnly cookie this code cannot read.
let accessToken: string | null = null;
let onSignedOut: () => void = () => {};
let onRulesChanged: () => void = () => {};

export const setAccessToken = (t: string | null) => { accessToken = t; };
export const setSignedOutHandler = (fn: () => void) => { onSignedOut = fn; };
/** Called when the organization starts to require two-factor sign-in while someone is working. */
export const setRulesChangedHandler = (fn: () => void) => { onRulesChanged = fn; };
export const csrfToken = () => document.cookie.match(/(?:^|; )fs_csrf=([^;]+)/)?.[1] ?? "";
export const hasSession = () => csrfToken() !== "";

type Params = Record<string, string | number | boolean | null | undefined | string[]>;
interface Options { method?: string; params?: Params; body?: unknown; form?: FormData; signal?: AbortSignal }

export function toQuery(params: Params = {}): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "" || v === false) continue;
    if (Array.isArray(v)) v.forEach((x) => q.append(k, x)); else q.set(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : "";
}

async function toError(r: Response): Promise<ApiError> {
  const body = await r.json().catch(() => null);
  const e = body?.error;
  if (!e) return new ApiError(r.status, "network", r.status >= 500 ? "The server is not responding. Try again in a moment." : `Request failed (${r.status})`);
  let message: string = e.message;
  if (e.code === "validation_error" && Array.isArray(e.details) && e.details[0])
    message = `${String(e.details[0].loc?.at(-1) ?? "Input").replaceAll("_", " ")}: ${String(e.details[0].msg).replace(/^Value error, /, "")}`;
  return new ApiError(r.status, e.code, message, e.details, e.request_id);
}

async function send(path: string, o: Options): Promise<Response> {
  const headers: Record<string, string> = {};
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
  if (o.body !== undefined) headers["Content-Type"] = "application/json";
  if (path.startsWith("/auth/")) headers["X-CSRF-Token"] = csrfToken();
  try {
    return await fetch(`${BASE}${path}${toQuery(o.params)}`, {
      method: o.method ?? "GET", headers, signal: o.signal, credentials: "same-origin",
      body: o.form ?? (o.body !== undefined ? JSON.stringify(o.body) : undefined),
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError(0, "network", "Cannot reach the server. Check your connection and try again.");
  }
}

let refreshing: Promise<TokenResponse> | null = null;

async function doRefresh(): Promise<TokenResponse> {
  for (let attempt = 0; ; attempt++) {
    const r = await send("/auth/refresh", { method: "POST" });
    if (r.ok) {
      const t: TokenResponse = await r.json();
      setAccessToken(t.access_token);
      return t;
    }
    const e = await toError(r);
    // Another tab rotated the cookie first; the browser already holds the new one.
    if (e.code === "refresh_superseded" && attempt < 2) { await new Promise((res) => setTimeout(res, 250)); continue; }
    throw e;
  }
}

/** One refresh at a time, across every tab of this browser. */
export function refreshSession(): Promise<TokenResponse> {
  const run = async (): Promise<TokenResponse> =>
    navigator.locks ? await navigator.locks.request("fs-refresh", () => doRefresh()) : doRefresh();
  refreshing ??= run().finally(() => { refreshing = null; });
  return refreshing;
}

export async function request(path: string, o: Options = {}): Promise<Response> {
  let r = await send(path, o);
  if (r.status === 401 && !["/auth/login", "/auth/login/code", "/auth/refresh"].includes(path)) {
    try {
      await refreshSession();
    } catch (e) {
      if (e instanceof ApiError && (e.status === 401 || e.status === 403)) { setAccessToken(null); onSignedOut(); }
      throw e;
    }
    r = await send(path, o);
  }
  if (!r.ok) {
    const e = await toError(r);
    if (e.code === "mfa_setup_required") onRulesChanged();
    throw e;
  }
  return r;
}

async function json<T>(path: string, o?: Options): Promise<T> {
  const r = await request(path, o);
  return (r.status === 204 ? undefined : await r.json()) as T;
}

export const api = {
  get: <T>(path: string, params?: Params, signal?: AbortSignal) => json<T>(path, { params, signal }),
  post: <T>(path: string, body?: unknown) => json<T>(path, { method: "POST", body }),
  put: <T>(path: string, body: unknown) => json<T>(path, { method: "PUT", body }),
  patch: <T>(path: string, body: unknown) => json<T>(path, { method: "PATCH", body }),
  delete: <T>(path: string) => json<T>(path, { method: "DELETE" }),
  upload: <T>(path: string, form: FormData) => json<T>(path, { method: "POST", form }),
};

/** Authenticated download: files are never reachable through a plain URL. */
export async function download(path: string, params?: Params): Promise<void> {
  const r = await request(path, { params });
  const cd = r.headers.get("content-disposition") ?? "";
  const utf8 = cd.match(/filename\*=utf-8''([^;]+)/i)?.[1];
  const name = utf8 ? decodeURIComponent(utf8) : cd.match(/filename="([^"]+)"/)?.[1] ?? "download";
  const url = URL.createObjectURL(await r.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export interface SseMessage { event: string; data: string }

/** Splits an SSE byte stream into messages; tolerates chunks that end mid-message. */
export function createSseParser() {
  let buffer = "";
  return (chunk: string): SseMessage[] => {
    buffer += chunk;
    const parts = buffer.split("\n\n");
    buffer = parts.pop() ?? "";
    return parts.map((p) => ({
      event: p.match(/^event: (.*)$/m)?.[1] ?? "message",
      data: [...p.matchAll(/^data: (.*)$/gm)].map((m) => m[1]).join("\n"),
    }));
  };
}

/** EventSource cannot send an Authorization header, so the stream is read with fetch. */
export async function stream(path: string, onMessage: (m: SseMessage) => void, signal: AbortSignal): Promise<void> {
  const r = await request(path, { signal });
  const reader = r.body!.pipeThrough(new TextDecoderStream()).getReader();
  const parse = createSseParser();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    parse(value).forEach(onMessage);
  }
}
