export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

export type User = { id: string; email: string };
export type Session = { access_token: string; refresh_token: string; user: User };
export type Message = { role: string; content: string; created_at?: string };
export type Memory = { id: string; text: string; kind: string; status: string; created_at?: string };

export async function api<T>(path: string, options: RequestInit = {}, token?: string): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, { ...options, headers, cache: "no-store" });
  } catch {
    throw new Error("Could not reach the Personal AI service. Check the API URL and try again.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data?.detail === "string" ? `${data.detail} (HTTP ${response.status})` : `Request failed (${response.status}).`);
  return data as T;
}

export function savedToken(): string | null {
  return typeof window === "undefined" ? null : localStorage.getItem("pa_token");
}
