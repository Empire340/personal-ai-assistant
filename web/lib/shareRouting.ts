// Share-target routing: text shared into Musk AI (PWA share target,
// GET /dashboard?title&text&url) must not silently land in one place.
// The landing asks Quick response vs Chat with T-Wise and preserves the
// shared text exactly until Musk picks.

export const SHARED_QUICK_KEY = "pa-shared-quick-response";
export const SHARED_CHAT_KEY = "pa-shared-chat";
export const QUICK_RESPONSE_EVENT = "pa-quick-response";

export type ShareChoice = "quick" | "chat";

/** Combine share-target params into one preserved text. Title first only
 *  when it adds information; a url already inside the text is not repeated. */
export function parseSharedText(params: URLSearchParams): string {
  const title = (params.get("title") || "").trim();
  const text = (params.get("text") || "").trim();
  const url = (params.get("url") || "").trim();
  const parts: string[] = [];
  if (title && title !== text && !text.includes(title)) parts.push(title);
  if (text) parts.push(text);
  if (url && !text.includes(url) && url !== title) parts.push(url);
  return parts.join("\n").trim();
}

export function hasSharedParams(params: URLSearchParams): boolean {
  return ["title", "text", "url"].some((key) => (params.get(key) || "").trim() !== "");
}

/** Where each choice lands. Quick response lives on the dashboard overlay;
 *  chat lands in the T-Wise composer (prefilled, never auto-sent). */
export function shareDestination(choice: ShareChoice): { storageKey: string; href: string } {
  return choice === "quick"
    ? { storageKey: SHARED_QUICK_KEY, href: "/dashboard" }
    : { storageKey: SHARED_CHAT_KEY, href: "/dashboard/ai" };
}

export function stashSharedText(choice: ShareChoice, text: string): string {
  const { storageKey, href } = shareDestination(choice);
  try { sessionStorage.setItem(storageKey, text); } catch { /* private mode: event path still works */ }
  return href;
}

/** Read-and-clear a stashed shared text so it is used exactly once. */
export function takeSharedText(choice: ShareChoice): string {
  const { storageKey } = shareDestination(choice);
  try {
    const value = sessionStorage.getItem(storageKey) || "";
    if (value) sessionStorage.removeItem(storageKey);
    return value;
  } catch { return ""; }
}
