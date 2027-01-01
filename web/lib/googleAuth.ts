import type { Session } from "./api";

/** Result of parsing a Supabase OAuth callback (hash or query). */
export type GoogleCallback =
  | { kind: "session"; session: Session; callbackType: string }
  | { kind: "error"; message: string }
  | { kind: "none" };

/** Specific, safe wording for OAuth callback failures. */
export function googleErrorMessage(error: string, description = ""): string {
  const text = `${error} ${description}`.toLowerCase();
  if (text.includes("cancel")) {
    return "Google sign-in was cancelled. Tap Continue with Google "
      + "to try again, or sign in with email below.";
  }
  if (text.includes("access_denied") || text.includes("not authorized")
      || text.includes("test user") || text.includes("developer")
      || text.includes("403")) {
    return "Google blocked this account. While Google sign-in is in "
      + "testing, only approved test accounts can use it. Try the "
      + "approved Google account, or sign in with email below.";
  }
  if (text.includes("redirect") || text.includes("origin")) {
    return "Google sign-in is not approved for this site address. "
      + "Open https://musk-ai.pages.dev/sign-in and try again.";
  }
  if (text.includes("expired") || text.includes("otp_expired")) {
    return "That sign-in link has expired. Request a new one below.";
  }
  return "Google sign-in did not finish. Try again, or sign in "
    + "with email below.";
}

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

  const errorCode = get("error_code") || get("error");
  const errorDescription = get("error_description");
  if (errorCode || errorDescription) {
    return {
      kind: "error",
      message: googleErrorMessage(
        errorCode, errorDescription.replace(/\+/g, " ")),
    };
  }

  const accessToken = get("access_token");
  if (!accessToken) return { kind: "none" };

  const claims = jwtClaims(accessToken);
  const expiresIn = Number(get("expires_in"));
  const expiresAt = Number(get("expires_at"));
  return {
    kind: "session",
    callbackType: get("type"),
    session: {
      access_token: accessToken,
      refresh_token: get("refresh_token"),
      expires_in: Number.isFinite(expiresIn) && expiresIn > 0 ? expiresIn : undefined,
      expires_at: Number.isFinite(expiresAt) && expiresAt > 0 ? expiresAt : undefined,
      user: { id: claims.sub || "", email: claims.email || "" },
    },
  };
}
