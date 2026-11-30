import type { TurnOut } from "./types";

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
  if (ct.includes("application/x-ndjson")) return r as T;
  return (ct.includes("application/json") ? await r.json() : await r.blob()) as T;
}

export function newKey(): string { return crypto.randomUUID(); }

export type TurnActivity =
  | { type: "planning" }
  | { type: "tool_start"; tool: string; path: string }
  | { type: "tool_end"; tool: string; status: string };

export async function requestTurn(
  json: unknown,
  signal: AbortSignal,
  onActivity: (event: TurnActivity) => void,
): Promise<TurnOut> {
  const result = await api<TurnOut | Response>("/api/agent/turn", {
    method: "POST", json, signal, headers: { Accept: "application/x-ndjson" },
  });
  if (!(result instanceof Response)) return result;
  const reader = result.body?.pipeThrough(new TextDecoderStream()).getReader();
  if (!reader) throw new ApiError(502, "STREAM_ENDED", "No reply received");
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += value;
      let newline = buffer.indexOf("\n");
      while (newline >= 0) {
        const event = JSON.parse(buffer.slice(0, newline)) as TurnActivity | { type: "result"; turn: TurnOut } | { type: "error"; code: string };
        buffer = buffer.slice(newline + 1);
        if (event.type === "result") return event.turn;
        if (event.type === "error") throw new ApiError(500, event.code, "Turn failed");
        onActivity(event);
        newline = buffer.indexOf("\n");
      }
    }
    throw new ApiError(502, "STREAM_ENDED", "No reply received");
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}
