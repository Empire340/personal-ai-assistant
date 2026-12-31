import type { Session } from "./api";

/** Result of parsing a Supabase OAuth callback (hash or query). */
export type GoogleCallback =
  | { kind: "session"; session: Session }
  | { kind: "error"; message: string }
  | { kind: "none" };

function jwtClaims(token: string): { sub?: string; email?: string } {
  try {
    const part = token.split(".")[1];
    if (!part) return {};
    const json = atob(part.replace(/-/g, "+").replace(/_/g, "/"));
    const claims = JSON.parse(json) as { sub?: unknown; email?: unknown };
    return {
      sub: typeof claims.sub === "string" ? claims.sub : undefined,
      email: typeof claims.email === "string" ? claims.email : undefined,
    };
  } catch {
    return {};
  }
}

/**
 * Parse the Supabase Google callback. On success Supabase redirects to
 * /sign-in with `#access_token=…&refresh_token=…&expires_in=…`; on
 * failure it returns `error` / `error_description` (hash or query).
 * Pure and unit-tested; the page stores the session and routes on.
 */
export function parseGoogleCallback(hash: string, search = ""): GoogleCallback {
  const fromHash = new URLSearchParams((hash || "").replace(/^#/, ""));
  const fromQuery = new URLSearchParams((search || "").replace(/^\?/, ""));
  const get = (key: string) => fromHash.get(key) || fromQuery.get(key) || "";

  const error = get("error_description") || get("error");
  if (error) {
    return {
      kind: "error",
      message: `Google sign-in did not finish: ${error.replace(/\+/g, " ")}`,
    };
  }

  const accessToken = get("access_token");
  if (!accessToken) return { kind: "none" };

  const claims = jwtClaims(accessToken);
  const expiresIn = Number(get("expires_in"));
  const expiresAt = Number(get("expires_at"));
  return {
    kind: "session",
    session: {
      access_token: accessToken,
      refresh_token: get("refresh_token"),
      expires_in: Number.isFinite(expiresIn) && expiresIn > 0 ? expiresIn : undefined,
      expires_at: Number.isFinite(expiresAt) && expiresAt > 0 ? expiresAt : undefined,
      user: { id: claims.sub || "", email: claims.email || "" },
    },
  };
}
