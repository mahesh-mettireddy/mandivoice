export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public extra: Record<string, unknown> = {}) {
    super(message);
  }
}

let csrf = "";
export function setCsrf(t: string) { csrf = t; }

export async function api<T = any>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers = new Headers(init.headers);
  let body = init.body;
  if (init.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(init.json);
  }
  if (csrf && init.method && init.method !== "GET") headers.set("X-CSRF-Token", csrf);
  let r: Response;
  try {
    r = await fetch(path, { ...init, body, headers, credentials: "same-origin" });
  } catch {
    throw new ApiError(0, "OFFLINE", "no connection");
  }
  if (!r.ok) {
    let code = "HTTP_ERROR", msg = r.statusText, extra: Record<string, unknown> = {};
    try {
      const j = await r.json();
      const e = j.error ?? j.detail?.error ?? {};
      code = e.code ?? code; msg = e.message ?? msg; extra = e;
    } catch { /* not json */ }
    throw new ApiError(r.status, code, msg, extra);
  }
  const ct = r.headers.get("content-type") ?? "";
  return (ct.includes("application/json") ? await r.json() : await r.blob()) as T;
}

export function newKey(): string { return crypto.randomUUID(); }
