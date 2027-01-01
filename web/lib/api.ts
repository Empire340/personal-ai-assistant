export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

export type User = { id: string; email: string };
export type Session = { access_token: string; refresh_token: string; expires_at?: number; expires_in?: number; user: User };
export type Message = { role: string; content: string; created_at?: string };
export type Memory = { id: string; text: string; kind: string; status: string; created_at?: string };
export type ChatResult = {
  reply: string;
  provider?: string;
  recalled?: { id: string; text: string }[];
  /** True when the reply arrived token-by-token over SSE. */
  streamed: boolean;
};

/** RequestInit plus a client-side deadline. `signal` still works as usual. */
export type ApiOptions = RequestInit & { timeoutMs?: number };

export class ApiError extends Error {
  readonly status?: number;
  readonly code: "http" | "network" | "timeout" | "aborted" | "stream";
  /** Stable server error code (e.g. email_not_confirmed), if sent. */
  readonly errorCode?: string;
  constructor(message: string, code: ApiError["code"] = "http", status?: number, errorCode?: string) {
    super(message);
    this.name = code === "aborted" ? "AbortError" : code === "timeout" ? "TimeoutError" : "ApiError";
    this.code = code;
    this.status = status;
    this.errorCode = errorCode;
  }
}

export function isAbortError(error: unknown): boolean {
  return error instanceof ApiError
    ? error.code === "aborted"
    : error instanceof DOMException && error.name === "AbortError";
}


/* --- Supabase session: access + refresh token, auto-refresh --- */
export function storeSession(session: Session) {
  if (typeof window === "undefined") return;
  // Clear every stale field first: a new session without a refresh
  // token/email must never inherit the previous account's.
  clearSession();
  localStorage.setItem("pa_token", session.access_token);
  if (session.refresh_token) localStorage.setItem("pa_refresh_token", session.refresh_token);
  const exp = session.expires_at || (session.expires_in ? Math.floor(Date.now()/1000)+session.expires_in : tokenExpiry(session.access_token));
  if (exp) localStorage.setItem("pa_expires_at", String(exp));
  if (session.user?.email) localStorage.setItem("pa_email", session.user.email);
}
export function clearSession() { if (typeof window!=="undefined") ["pa_token","pa_refresh_token","pa_expires_at","pa_email"].forEach(k=>localStorage.removeItem(k)); }
function tokenExpiry(token?: string|null): number|null {
  try { const part=token?.split(".")[1]; if(!part) return null; const json=JSON.parse(atob(part.replace(/-/g,"+").replace(/_/g,"/"))); return typeof json.exp==="number"?json.exp:null; } catch { return null; }
}
let refreshPromise: Promise<string|null>|null=null;
export async function refreshSession(): Promise<string|null> {
  if (typeof window==="undefined") return null;
  if (refreshPromise) return refreshPromise;
  const rt=localStorage.getItem("pa_refresh_token"); if(!rt) return null;
  refreshPromise=(async()=>{
    try {
      const r=await fetch(`${API_URL}/auth/refresh`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({refresh_token:rt}),cache:"no-store"});
      if(!r.ok) return null;
      const data=await r.json() as Session; if(!data.access_token) return null;
      storeSession(data); return data.access_token;
    } catch { return null; } finally { refreshPromise=null; }
  })();
  return refreshPromise;
}
/** Fresh token: refresh proactively within 60s of expiry. */
export async function freshToken(token?: string|null): Promise<string|null> {
  const current=token||savedToken(); if(!current) return refreshSession();
  const exp=Number(localStorage.getItem("pa_expires_at"))||tokenExpiry(current);
  if(exp && exp*1000-Date.now()<60_000) return (await refreshSession())||current;
  return current;
}
function redirectSignIn(){ if(typeof window!=="undefined" && !location.pathname.startsWith("/sign-in")) location.assign("/sign-in"); }

const NETWORK_MESSAGE = "Could not reach the Personal AI service. Check the API URL and try again.";

/**
 * Merge the caller's signal with an optional timeout into one signal.
 * Returns a cleanup function that must run when the request settles, plus
 * flags so callers can tell a user abort apart from a timeout.
 */
function deadline(signal: AbortSignal | null | undefined, timeoutMs?: number) {
  const controller = new AbortController();
  let timedOut = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const onAbort = () => controller.abort(signal?.reason);
  if (signal?.aborted) controller.abort(signal.reason);
  else signal?.addEventListener("abort", onAbort, { once: true });
  const arm = (ms?: number) => {
    if (timer) clearTimeout(timer);
    timer = undefined;
    if (ms && ms > 0 && !controller.signal.aborted) {
      timer = setTimeout(() => { timedOut = true; controller.abort(); }, ms);
    }
  };
  arm(timeoutMs);
  return {
    signal: controller.signal,
    /** Restart the countdown (streaming: an idle timeout, not a total cap). */
    arm,
    get timedOut() { return timedOut; },
    get userAborted() { return Boolean(signal?.aborted); },
    cleanup() {
      if (timer) clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
    },
  };
}

function detailMessage(data: unknown, status: number): string {
  const detail = (data as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail)) {
    const first = detail.find(item => item && typeof item === "object" && "msg" in item) as { msg?: unknown } | undefined;
    if (typeof first?.msg === "string") return first.msg;
  }
  return `Request failed (${status}).`;
}

async function readJson(response: Response): Promise<unknown> {
  const text = await response.text().catch(() => "");
  if (!text) return {};
  try { return JSON.parse(text); } catch { return {}; }
}

async function apiOnce<T>(path: string, options: ApiOptions = {}, token?: string): Promise<T> {
  const { timeoutMs, signal, ...init } = options;
  const headers = new Headers(init.headers);
  if (init.body) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const limit = deadline(signal, timeoutMs);
  try {
    let response: Response;
    try {
      response = await fetch(`${API_URL}${path}`, { ...init, headers, cache: "no-store", signal: limit.signal });
    } catch (error) {
      if (limit.userAborted) throw new ApiError("Request cancelled.", "aborted");
      if (limit.timedOut) throw new ApiError("The service took too long to respond. Please try again.", "timeout");
      if (isAbortError(error)) throw new ApiError("Request cancelled.", "aborted");
      throw new ApiError(NETWORK_MESSAGE, "network");
    }
    const data = await readJson(response);
    if (limit.userAborted) throw new ApiError("Request cancelled.", "aborted");
    if (limit.timedOut) throw new ApiError("The service took too long to respond. Please try again.", "timeout");
    if (!response.ok) {
      const serverCode = (data as { code?: unknown } | null)?.code;
      throw new ApiError(detailMessage(data, response.status), "http", response.status,
        typeof serverCode === "string" ? serverCode : undefined);
    }
    return data as T;
  } finally {
    limit.cleanup();
  }
}


export async function api<T>(path: string, options: ApiOptions = {}, token?: string): Promise<T> {
  const isAuth=path.startsWith("/auth/");
  const useToken=token && !isAuth ? (await freshToken(token))||token : token;
  try { return await apiOnce<T>(path,options,useToken); }
  catch(e){
    if(token && !isAuth && e instanceof ApiError && e.status===401){
      const renewed=await refreshSession();
      if(renewed) return apiOnce<T>(path,options,renewed); // retry once
      clearSession(); redirectSignIn();
    }
    throw e;
  }
}

type StreamEvent = {
  delta?: unknown;
  token?: unknown;
  content?: unknown;
  text?: unknown;
  done?: unknown;
  reply?: unknown;
  provider?: unknown;
  recalled?: unknown;
  error?: unknown;
  detail?: unknown;
};

export type StreamChatOptions = {
  onDelta?: (delta: string, accumulated: string) => void;
  signal?: AbortSignal;
  /** Deadline for the first byte/event; also the /chat fallback deadline. */
  timeoutMs?: number;
  /** Max silence between stream chunks once data is flowing. */
  idleTimeoutMs?: number;
};

/** Statuses that mean "no streaming endpoint here" rather than a real failure. */
const STREAM_UNSUPPORTED = new Set([404, 405, 501]);
/** Transient gateway failures before any delta: safe to retry via /chat. */
const STREAM_RETRYABLE = new Set([502, 503, 504]);

/**
 * POST /chat/stream (auth header, JSON {message}) and consume SSE frames:
 * `data: {"delta": "..."}` … then `data: {"done": true, "reply": "..."}`.
 * Falls back to POST /chat when the endpoint is missing/unsupported or dies
 * before producing any text — never after deltas, so a turn is never sent
 * twice once the user can see it. User aborts never fall back.
 */
async function streamChatOnce(message: string, token: string, options: StreamChatOptions = {}): Promise<ChatResult> {
  const { onDelta, signal, timeoutMs = 30_000, idleTimeoutMs = 30_000 } = options;
  const fallback = async (): Promise<ChatResult> => {
    const result = await api<Omit<ChatResult, "streamed">>(
      "/chat",
      { method: "POST", body: JSON.stringify({ message }), signal, timeoutMs: Math.max(timeoutMs, 60_000) },
      token,
    );
    return { ...result, reply: result.reply || "", streamed: false };
  };

  const limit = deadline(signal, timeoutMs);
  let accumulated = "";
  try {
    let response: Response;
    try {
      response = await fetch(`${API_URL}/chat/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, Accept: "text/event-stream" },
        body: JSON.stringify({ message }),
        cache: "no-store",
        signal: limit.signal,
      });
    } catch (error) {
      if (limit.userAborted || (isAbortError(error) && !limit.timedOut)) throw new ApiError("Request cancelled.", "aborted");
      // Timed out or unreachable before any text: one plain /chat attempt.
      limit.cleanup();
      return fallback();
    }

    const contentType = response.headers.get("content-type") || "";
    if (!response.ok) {
      const data = await readJson(response);
      if (STREAM_UNSUPPORTED.has(response.status) || STREAM_RETRYABLE.has(response.status)) {
        limit.cleanup();
        return fallback();
      }
      throw new ApiError(detailMessage(data, response.status), "http", response.status);
    }
    if (!contentType.includes("text/event-stream") || !response.body) {
      // A non-SSE 200: use a JSON reply if that is what came back.
      const data = await readJson(response) as { reply?: unknown; provider?: string; recalled?: ChatResult["recalled"] };
      if (typeof data?.reply === "string") return { reply: data.reply, provider: data.provider, recalled: data.recalled, streamed: false };
      limit.cleanup();
      return fallback();
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let finalReply: string | undefined;
    let provider: string | undefined;
    let recalled: ChatResult["recalled"];
    let sawDone = false;

    const handleFrame = (frame: string) => {
      const eventName = frame.match(/^event:\s*(\S+)/m)?.[1];
      if (eventName === "ready") return; // first byte flushed; model thinking
      for (const line of frame.split(/\r?\n/)) {
        if (!line.startsWith("data:")) continue; // comments, event:, id:, retry:
        const payload = line.slice(5).trim();
        if (!payload || payload === "[DONE]") { if (payload === "[DONE]") sawDone = true; continue; }
        let event: StreamEvent;
        try { event = JSON.parse(payload) as StreamEvent; }
        catch { // tolerate a plain-text delta frame
          accumulated += payload;
          onDelta?.(payload, accumulated);
          continue;
        }
        const failure = typeof event.error === "string" ? event.error : typeof event.detail === "string" ? event.detail : "";
        if (failure) throw new ApiError(failure, "stream");
        const delta = [event.delta, event.token, event.content, event.text].find(value => typeof value === "string") as string | undefined;
        if (delta) {
          accumulated += delta;
          onDelta?.(delta, accumulated);
        }
        if (event.done || eventName === "done") {
          sawDone = true;
          if (typeof event.reply === "string") finalReply = event.reply;
          if (typeof event.provider === "string") provider = event.provider;
          if (Array.isArray(event.recalled)) recalled = event.recalled as ChatResult["recalled"];
        }
      }
    };

    try {
      for (;;) {
        limit.arm(accumulated || sawDone ? idleTimeoutMs : timeoutMs);
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let split: number;
        while ((split = buffer.search(/\r?\n\r?\n/)) >= 0) {
          const frame = buffer.slice(0, split);
          buffer = buffer.slice(split).replace(/^\r?\n\r?\n/, "");
          handleFrame(frame);
        }
        if (sawDone) { await reader.cancel().catch(() => {}); break; }
      }
      buffer += decoder.decode();
      if (buffer.trim()) handleFrame(buffer);
    } catch (error) {
      await reader.cancel().catch(() => {});
      if (limit.userAborted) throw new ApiError("Request cancelled.", "aborted");
      if (error instanceof ApiError) throw error;
      if (limit.timedOut) {
        if (!accumulated) { limit.cleanup(); return fallback(); }
        throw new ApiError("The reply stalled partway through. What arrived is shown above.", "timeout");
      }
      if (!accumulated) { limit.cleanup(); return fallback(); }
      throw new ApiError("The connection dropped partway through the reply. What arrived is shown above.", "stream");
    }

    const reply = finalReply ?? accumulated;
    if (!reply && !sawDone) { limit.cleanup(); return fallback(); }
    return { reply, provider, recalled, streamed: true };
  } finally {
    limit.cleanup();
  }
}


export async function streamChat(message: string, token: string, options: StreamChatOptions = {}): Promise<ChatResult> {
  const useToken=(await freshToken(token))||token;
  try { return await streamChatOnce(message,useToken,options); }
  catch(e){
    if(e instanceof ApiError && e.status===401){
      const renewed=await refreshSession();
      if(renewed) return streamChatOnce(message,renewed,options);
      clearSession(); redirectSignIn();
    }
    throw e;
  }
}
export function savedToken(): string | null {
  return typeof window === "undefined" ? null : localStorage.getItem("pa_token");
}
