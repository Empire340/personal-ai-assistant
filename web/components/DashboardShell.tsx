"use client";

import { Fragment, ReactNode, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import Brand from "@/components/Brand";
import ReplyOverlay from "@/components/ReplyOverlay";
import { api, savedToken } from "@/lib/api";
import { VOICE_OPTIONS, customVoiceId, loadCustomVoices, loadSelectedVoice, saveSelectedVoice } from "@/lib/voices";

// Simplified menu (Musk): only four categories. Voice Chat lives inside
// AI (dropdown: voice on/off + pick a voice, History beside it) and
// Voice/Reply tools live inside Studio (same voice dropdown). No separate
// Voice Chat / Conversations / Voice Studio menu items.
const mainNav = [
  ["/dashboard", "⌂", "Home"],
  ["/dashboard/ai", "✳", "AI"],
  ["/dashboard/studio", "◇", "Studio"],
  ["/dashboard/settings", "⚙", "Settings"],
];
const mobileNav: [string, string, string, string?][] = [
  ["/dashboard", "⌂", "Home"],
  ["/dashboard/ai", "✳", "AI", "AI Assistant"],
  ["/dashboard/studio", "◇", "Studio"],
  ["/dashboard/settings", "⚙", "Settings"],
];

type AdminCheck = { is_admin?: boolean; user?: { is_admin?: boolean } };
function isAdmin(data: AdminCheck) {
  return data.is_admin === true || data.user?.is_admin === true;
}

export default function DashboardShell({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [email, setEmail] = useState("");
  const [admin, setAdmin] = useState(false);
  const [openMenu, setOpenMenu] = useState<string | null>(null);
  const [voiceOn, setVoiceOn] = useState(false);
  const [voiceId, setVoiceId] = useState("aria");
  const [customVoices, setCustomVoices] = useState<{ referenceId: string; name: string }[]>([]);
  const [overlayEnabled, setOverlayEnabled] = useState(true);
  const path = usePathname();
  const router = useRouter();

  useEffect(() => { setOpenMenu(null); }, [path]);

  useEffect(() => {
    const token = savedToken();
    if (!token) {
      router.replace("/sign-in");
      return;
    }
    setEmail(localStorage.getItem("pa_email") || "Your account");
    setReady(true);
    const saved = localStorage.getItem("pa_overlay_enabled");
    setOverlayEnabled(saved !== "0");
    setVoiceOn(localStorage.getItem("pa_chat_voice_enabled") === "1");
    setVoiceId(loadSelectedVoice());
    setCustomVoices(loadCustomVoices());
    let alive = true;
    api<AdminCheck>("/me", {}, token)
      .then((value) => {
        if (alive) setAdmin(isAdmin(value));
      })
      .catch(async (error) => {
        if (!(error instanceof Error) || !error.message.includes("404")) return;
        try {
          const value = await api<AdminCheck>("/admin/me", {}, token);
          if (alive) setAdmin(isAdmin(value));
        } catch {
          if (alive) setAdmin(false);
        }
      });
    const sync = (event: Event) => {
      if (event instanceof StorageEvent && event.key !== "pa_overlay_enabled") return;
      setOverlayEnabled(localStorage.getItem("pa_overlay_enabled") !== "0");
    };
    window.addEventListener("pa-overlay-change", sync);
    window.addEventListener("storage", sync);
    const voiceSync = () => {
      setVoiceOn(localStorage.getItem("pa_chat_voice_enabled") === "1");
      setVoiceId(loadSelectedVoice());
      setCustomVoices(loadCustomVoices());
    };
    window.addEventListener("pa-voice-change", voiceSync);
    return () => {
      alive = false;
      window.removeEventListener("pa-overlay-change", sync);
      window.removeEventListener("storage", sync);
      window.removeEventListener("pa-voice-change", voiceSync);
    };
  }, [router]);

  function signOut() {
    localStorage.removeItem("pa_token"); localStorage.removeItem("pa_refresh_token"); localStorage.removeItem("pa_expires_at");
    localStorage.removeItem("pa_email");
    router.replace("/sign-in");
  }
  function toggleOverlay() {
    const next = !overlayEnabled;
    localStorage.setItem("pa_overlay_enabled", next ? "1" : "0");
    setOverlayEnabled(next);
    window.dispatchEvent(new Event("pa-overlay-change"));
  }

  function toggleVoice() {
    const next = !voiceOn;
    setVoiceOn(next);
    localStorage.setItem("pa_chat_voice_enabled", next ? "1" : "0");
    window.dispatchEvent(new Event("pa-voice-change"));
    setOpenMenu(null);
    if (next && !path.startsWith("/dashboard/ai")) router.push("/dashboard/ai");
  }
  function pickVoice(id: string) {
    setVoiceId(id);
    saveSelectedVoice(id);
    window.dispatchEvent(new Event("pa-voice-change"));
    setOpenMenu(null); // dropdown returns/closes, keyboard opens in AI chat
    if (path.startsWith("/dashboard/ai")) window.dispatchEvent(new Event("pa-focus-composer"));
  }
  const voiceName = VOICE_OPTIONS.find((v) => v.id === voiceId)?.name
    || customVoices.find((v) => customVoiceId(v.referenceId) === voiceId)?.name || "Voice";
  // Shared dropdown for a category: voice on/off + pick a voice.
  function voiceDropdown(category: string) {
    if (openMenu !== category) return null;
    return (
      <div className="category-dropdown" role="menu" aria-label={`${category} voice options`}>
        <button type="button" role="switch" aria-checked={voiceOn} className="category-dropdown-row" onClick={toggleVoice}>
          <span>🎙 Voice {voiceOn ? "on" : "off"}</span><i aria-hidden="true">{voiceOn ? "●" : "○"}</i>
        </button>
        <div className="category-dropdown-label">Pick a voice · {voiceName}</div>
        {VOICE_OPTIONS.map((v) => (
          <button key={v.id} type="button" role="menuitemradio" aria-checked={voiceId === v.id}
            className={`category-dropdown-row ${voiceId === v.id ? "selected" : ""}`} onClick={() => pickVoice(v.id)}>
            <span>{v.name}<small>{v.gender} · {v.description}</small></span>{voiceId === v.id && <i aria-hidden="true">✓</i>}
          </button>
        ))}
        {customVoices.map((v) => { const id = customVoiceId(v.referenceId); return (
          <button key={id} type="button" role="menuitemradio" aria-checked={voiceId === id}
            className={`category-dropdown-row ${voiceId === id ? "selected" : ""}`} onClick={() => pickVoice(id)}>
            <span>{v.name}<small>Saved voice</small></span>{voiceId === id && <i aria-hidden="true">✓</i>}
          </button> ); })}
        {category === "Studio" && <>
          <a className="category-dropdown-row" href="/dashboard/studio/voice"><span>♫ Voice Studio<small>Voice notes, preview before sending</small></span></a>
          <a className="category-dropdown-row" href="/dashboard/studio/reply"><span>↗ Reply Studio<small>Human replies, no tags</small></span></a>
        </>}
        {category === "Settings" && admin && (
          <a className="category-dropdown-row" href="/dashboard/admin"><span>⌘ Admin<small>Owner Control</small></span></a>
        )}
      </div>
    );
  }

  // Studio stays highlighted for its sub-pages, except Voice Studio which
  // has its own entry; Home only matches exactly so it isn't always active.
  const studioActive = path.startsWith("/dashboard/studio");
  const aiActive = path.startsWith("/dashboard/ai") || path.startsWith("/dashboard/voice-chat") || path.startsWith("/dashboard/conversations");
  function isActive(href: string) {
    if (href === "/dashboard/studio") return studioActive;
    if (href === "/dashboard/ai") return aiActive;
    if (href === "/dashboard/settings") return path.startsWith("/dashboard/settings") || path.startsWith("/dashboard/admin");
    if (href === "/dashboard") return path === href;
    return path === href || path.startsWith(`${href}/`);
  }
  const current = (href: string) => (isActive(href) ? ("page" as const) : undefined);
  const activeClass = (href: string) => (isActive(href) ? "active" : "");

  if (!ready)
    return (
      <main id="main-content" tabIndex={-1} className="dashboard-loading" role="status" aria-live="polite">
        <span className="loader" aria-hidden="true" /> Opening your space…
      </main>
    );

  return (
    <div className="dashboard-app">
      <aside className="sidebar" aria-label="Dashboard sidebar">
        <Brand compact />
        <div className="side-label" aria-hidden="true">
          YOUR WORKSPACE
        </div>
        <nav aria-label="Primary">
          {mainNav.map(([href, icon, label]) => (
            <Fragment key={href}>
              <div className={`category-row category-row-${label.toLowerCase()}`}>
                <a href={href} className={activeClass(href)} aria-current={current(href)}>
                  <span aria-hidden="true">{icon}</span><span className="nav-label">{label}</span>
                </a>
                {label !== "Home" && (
                  <button type="button" className="category-dropdown-button"
                    aria-haspopup="menu" aria-expanded={openMenu === label}
                    aria-label={`${label} voice options`}
                    onClick={() => { setCustomVoices(loadCustomVoices()); setOpenMenu(openMenu === label ? null : label); }}>
                    🎙 {voiceName} ⌄
                  </button>
                )}
                {label === "AI" && (
                  <a href="/dashboard/ai?history=1" className="history-side-button" aria-label="History — past conversations">◷ History</a>
                )}
              </div>
              {voiceDropdown(label)}
            </Fragment>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="sidebar-note">
            <span aria-hidden="true">✧</span>
            <div>
              <b>Your AI, your way.</b>
              <small>A space to think out loud.</small>
            </div>
          </div>
          <button type="button" className="profile-row" onClick={signOut} aria-label={`Sign out (${email})`}>
            <span className="avatar" aria-hidden="true">
              {email.charAt(0).toUpperCase()}
            </span>
            <span className="profile-name" aria-hidden="true">
              {email}
              <small>Sign out ↗</small>
            </span>
            <b aria-hidden="true">···</b>
          </button>
        </div>
      </aside>

      <div className="dash-main">
        <header className="dash-top">
          <div className="mobile-brand">
            <Brand compact />
          </div>
          <div className="top-greeting" aria-hidden="true">
            YOUR PERSONAL SPACE
          </div>
          <div className="top-actions">
            <button
              type="button"
              className={`overlay-header-toggle ${overlayEnabled ? "enabled" : ""}`}
              role="switch"
              aria-checked={overlayEnabled}
              aria-label="Reply Overlay / PiP"
              title="Toggle the Reply Overlay / picture-in-picture"
              onClick={toggleOverlay}
            >
              <span aria-hidden="true">Overlay/PiP</span>
              <i aria-hidden="true" />
            </button>
            <div className="top-user">
              <span className="status-dot" aria-hidden="true" /> Private workspace{" "}
              <span className="avatar avatar-small" aria-hidden="true">
                {email.charAt(0).toUpperCase()}
              </span>
            </div>
          </div>
        </header>
        <main id="main-content" tabIndex={-1} className="dash-content">
          {children}
        </main>
      </div>

      <nav className="mobile-nav" aria-label="Mobile">
        {[...mobileNav, ...(admin ? [["/dashboard/admin", "⌘", "Admin"] as [string, string, string]] : [])].map(
          ([href, icon, label, fullLabel]) => (
            <a
              key={href}
              href={href}
              className={activeClass(href)}
              aria-current={current(href)}
              aria-label={fullLabel}
            >
              <span aria-hidden="true">{icon}</span>
              <small aria-hidden={fullLabel ? true : undefined}>{label}</small>
            </a>
          ),
        )}
      </nav>

      <ReplyOverlay
        enabled={overlayEnabled}
        setEnabled={(value) => {
          localStorage.setItem("pa_overlay_enabled", value ? "1" : "0");
          setOverlayEnabled(value);
          window.dispatchEvent(new Event("pa-overlay-change"));
        }}
      />
    </div>
  );
}
