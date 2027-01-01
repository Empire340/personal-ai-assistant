export const THEMES = [
  { id: "premium", name: "Premium Blended", note: "Peach, rose and lavender glass", swatch: "linear-gradient(135deg,#fff1ea,#f6eefc 55%,#dff7ec)", accent: "#e10600", scheme: "light" },
  { id: "black", name: "Precision Black", note: "Near-black monochrome, red orb accent", swatch: "linear-gradient(135deg,#050505,#171717 60%,#2a2a2a)", accent: "#ff3b30", scheme: "dark" },
  { id: "orange", name: "Orange", note: "Warm amber and tangerine luxury", swatch: "linear-gradient(135deg,#fff3e2,#ffd9ae 55%,#ff8a3d)", accent: "#e85d04", scheme: "light" },
  { id: "champagne", name: "Champagne Gold", note: "Ivory, champagne and soft gold", swatch: "linear-gradient(135deg,#fffaf0,#f3e3c2 55%,#c9a45c)", accent: "#9a741f", scheme: "light" },
  { id: "sapphire", name: "Midnight Sapphire", note: "Deep sapphire with silver light", swatch: "linear-gradient(135deg,#071426,#12325e 60%,#7dd3fc)", accent: "#38bdf8", scheme: "dark" },
] as const;
export type ThemeId = typeof THEMES[number]["id"];
export const DEFAULT_THEME: ThemeId = "black";
export function isThemeId(value: string | null): value is ThemeId {
  return THEMES.some((theme) => theme.id === value);
}
export function themeStorageKey(email?: string | null) {
  // v3 (2027-01-01): a theme saved under v2 (e.g. light Premium picked
  // while testing) kept overriding the approved Precision Black main
  // look on Musk's device. New key = every device lands on Precision
  // Black once; a theme picked in Settings after that still persists.
  return `pa_theme_v3:${(email || "guest").trim().toLowerCase()}`;
}
export function loadTheme(email?: string | null): ThemeId {
  if (typeof window === "undefined") return DEFAULT_THEME;
  const saved = localStorage.getItem(themeStorageKey(email));
  return isThemeId(saved) ? saved : DEFAULT_THEME;
}
export function applyTheme(id: ThemeId) {
  if (typeof document === "undefined") return;
  const theme = THEMES.find((item) => item.id === id) || THEMES[0];
  document.documentElement.dataset.theme = theme.id;
  document.documentElement.style.colorScheme = theme.scheme;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme.accent);
}
export function saveTheme(id: ThemeId, email?: string | null) {
  localStorage.setItem(themeStorageKey(email), id);
  applyTheme(id);
  window.dispatchEvent(new CustomEvent("pa-theme-change", { detail: id }));
}
