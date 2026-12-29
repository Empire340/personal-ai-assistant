"use client";

import { Fragment, ReactNode, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import Brand from "@/components/Brand";
import ReplyOverlay from "@/components/ReplyOverlay";
import { api, savedToken } from "@/lib/api";

// Simplified menu (Musk): only four categories. Voice Chat lives inside
// AI (dropdown: voice on/off + pick a voice, History beside it) and
// Voice/Reply tools live inside Studio (same voice dropdown). No separate
// Voice Chat / Conversations / Voice Studio menu items.
const mainNav = [
  ["/dashboard", "⌂", "Home"],
  ["/dashboard/ai", "🤖", "AI"],
  ["/dashboard/studio", "🎙", "Studio"],
  ["/dashboard/settings", "⚙", "Settings"],
];
const mobileNav: [string, string, string, string?][] = [
  ["/dashboard", "⌂", "Home"],
  ["/dashboard/ai", "🤖", "AI", "AI Assistant"],
  ["/dashboard/studio", "🎙", "Studio"],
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
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyItems, setHistoryItems] = useState<{id?:number;role:string;content:string}[]>([]);
  const [historyNote, setHistoryNote] = useState("");
  const [overlayEnabled, setOverlayEnabled] = useState(true);
  const path = usePathname();
  const router = useRouter();

  useEffect(() => { setHistoryOpen(false); }, [path]);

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
    return () => {
      alive = false;
      window.removeEventListener("pa-overlay-change", sync);
      window.removeEventListener("storage", sync);
    };
  }, [router]);

  function signOut() {
    localStorage.removeItem("pa_token"); localStorage.removeItem("pa_refresh_token"); localStorage.removeItem("pa_expires_at");
    localStorage.removeItem("pa_email");
    router.replace("/sign-in");
  }
  function toggleOverlay() { // kept for Settings sync
    const next = !overlayEnabled;
    localStorage.setItem("pa_overlay_enabled", next ? "1" : "0");
    setOverlayEnabled(next);
    window.dispatchEvent(new Event("pa-overlay-change"));
  }

  async function toggleHistory() {
    const next = !historyOpen; setHistoryOpen(next);
    if (!next) return;
    const token = savedToken(); if (!token) { setHistoryNote("Sign in again."); return; }
    setHistoryNote("Loading…");
    try { const r = await api<{messages:{id?:number;role:string;content:string}[]}>("/conversations?limit=1000", {}, token); setHistoryItems((r.messages||[]).filter(m=>m.role==="user").slice(-12).reverse()); setHistoryNote(""); }
    catch (e) { setHistoryNote(e instanceof Error ? e.message : "Could not load history."); }
  }
  function openHistoryItem(content: string) { localStorage.setItem("pa_prompt", content); router.push("/dashboard/ai"); }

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
    <div className={`dashboard-app${aiActive ? " chat-route" : ""}`}>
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
              </div>
              {label === "AI" && (
                <div className="history-dropdown">
                  <button type="button" className="history-dropdown-button" aria-haspopup="true" aria-expanded={historyOpen} onClick={() => void toggleHistory()}>
                    <span aria-hidden="true">◷</span> History <span aria-hidden="true">{historyOpen ? "▴" : "▾"}</span>
                  </button>
                  {historyOpen && (
                    <div className="history-dropdown-list">
                      {historyNote ? <p>{historyNote}</p> : historyItems.length ? historyItems.map((m, i) => (
                        <button key={m.id ?? i} type="button" onClick={() => openHistoryItem(m.content)}>{m.content}</button>
                      )) : <p>No past chats yet.</p>}
                    </div>
                  )}
                </div>
              )}
              {label === "Settings" && admin && (
                <div className="category-row"><a href="/dashboard/admin"><span aria-hidden="true">⌘</span><span className="nav-label">Admin</span></a></div>
              )}
            </Fragment>
          ))}
        </nav>
        <div className="sidebar-bottom">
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

      {/* No floating overlay orb over the plain chat composer. */}
      {!aiActive && <ReplyOverlay
        enabled={overlayEnabled}
        setEnabled={(value) => {
          localStorage.setItem("pa_overlay_enabled", value ? "1" : "0");
          setOverlayEnabled(value);
          window.dispatchEvent(new Event("pa-overlay-change"));
        }}
      />}
    </div>
  );
}
