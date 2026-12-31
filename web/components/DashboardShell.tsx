"use client";

import { Fragment, ReactNode, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import Brand from "@/components/Brand";
import ReplyOverlay from "@/components/ReplyOverlay";
import ShareRouter from "@/components/ShareRouter";
import { api, savedToken } from "@/lib/api";
import styles from "./DashboardShell.module.css";

// Simplified menu (Musk): Home, AI with the History dropdown directly
// under it, and Studio as one premium dropdown holding its tools.
// Settings lives only in the navigation settings bar below; Memory is
// inside that Settings dropdown. No duplicate entries anywhere.
const studioLinks: [string, string, string][] = [
  ["/dashboard/studio/voice", "🎙", "Voice Studio"],
  ["/dashboard/studio/reply", "💬", "Smart Reply"],
  ["/dashboard/studio/image", "▧", "Image Studio"],
];
const mobileNav: [string, string, string, string?][] = [
  ["/dashboard", "🏠", "Home"],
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
  const [studioOpen, setStudioOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [menuSearch, setMenuSearch] = useState("");
  const [historyItems, setHistoryItems] = useState<{id?:number;role:string;content:string}[]>([]);
  const [historyNote, setHistoryNote] = useState("");
  const [overlayEnabled, setOverlayEnabled] = useState(true);
  const path = usePathname();
  const router = useRouter();

  useEffect(() => { setHistoryOpen(false); setStudioOpen(path.startsWith("/dashboard/studio")); setSettingsOpen(path.startsWith("/dashboard/settings")); }, [path]);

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

  // Studio stays highlighted for its sub-pages; Home only matches
  // exactly so it isn't always active.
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
  const query = menuSearch.trim().toLowerCase();
  const matches = (label: string) => !query || label.toLowerCase().includes(query);
  const aiLabel = aiActive ? "Main chat" : "AI";
  const visibleStudioLinks = studioLinks.filter(([, , label]) => matches(label));
  const studioVisible = matches("Studio") || visibleStudioLinks.length > 0;

  if (!ready)
    return (
      <main id="main-content" tabIndex={-1} className="dashboard-loading" role="status" aria-live="polite">
        <span className="loader" aria-hidden="true" /> Opening your space…
      </main>
    );

  return (
    <div className={`dashboard-app${aiActive ? " chat-route" : ""} ${styles.root}`}>
      <aside className="sidebar" aria-label="Dashboard sidebar">
        <Brand compact />
        <div className="side-label" aria-hidden="true">
          YOUR WORKSPACE
        </div>
        <div className="muse-menu-tools"><input value={menuSearch} onChange={e=>setMenuSearch(e.target.value)} placeholder="Search" aria-label="Search menu"/><a href="/dashboard/ai" aria-label="New chat" title="New chat">✎</a></div>
        <nav aria-label="Primary" className="muse-menu-list">
          <div className="muse-menu-label">TABS</div>
          {matches("Home")&&<a href="/dashboard" className={activeClass("/dashboard")} aria-current={current("/dashboard")}><span>🏠</span><span className="nav-label">Home</span></a>}
          {(matches(aiLabel)||matches("History"))&&<a href="/dashboard/ai" className={activeClass("/dashboard/ai")} aria-current={current("/dashboard/ai")}><span>🤖</span><span className="nav-label">{aiLabel}</span></a>}
          {(matches("History")||matches(aiLabel))&&<div className="history-dropdown"><button type="button" className="history-dropdown-button" aria-expanded={historyOpen} aria-controls="shell-history-panel" onClick={()=>void toggleHistory()}><span>◷</span> History <span className={styles.togglePill}>{historyOpen?"Close":"Open"}</span></button>{historyOpen&&<div className="history-dropdown-list" id="shell-history-panel">{historyNote?<p>{historyNote}</p>:historyItems.length?historyItems.filter(m=>m.content.toLowerCase().includes(menuSearch.toLowerCase())).map((m,i)=><button key={m.id??i} type="button" onClick={()=>openHistoryItem(m.content)}><span className={styles.historyTitle}>{m.content}</span><span className={styles.openPill}>Open</span></button>):<p>No past chats yet.</p>}</div>}</div>}
          {studioVisible&&<><div className="muse-menu-label">MORE</div>
          <div className="studio-dropdown"><button type="button" className={`studio-dropdown-button${studioActive?" active":""}`} aria-expanded={studioOpen} aria-controls="shell-studio-panel" onClick={()=>setStudioOpen(!studioOpen)}><span>🎙</span> Studio <span className={styles.togglePill}>{studioOpen?"Close":"Open"}</span></button>{studioOpen&&<div className="studio-dropdown-list" id="shell-studio-panel">{visibleStudioLinks.map(([href,icon,label])=><a key={label} href={href} className={activeClass(href)} aria-current={current(href)}><span>{icon}</span><span className={styles.historyTitle}>{label}</span><span className={styles.openPill}>Open</span></a>)}</div>}</div></>}
        </nav>
        <div className="settings-bar"><button type="button" aria-expanded={settingsOpen} onClick={()=>setSettingsOpen(!settingsOpen)}><span>⚙</span> Settings <span className={styles.togglePill}>{settingsOpen?"Close":"Open"}</span></button>{settingsOpen&&<div className="settings-bar-list">{[["profile","👤","Personal Profile"],["memory","✦","Memory"],["overlay","▣","Overlay / PiP"],["voices","🎙","Voices"],["appearance","◐","Appearance"],].filter(([, ,l])=>l.toLowerCase().includes(menuSearch.toLowerCase())).map(([id,icon,text])=><a key={id} href={`/dashboard/settings#${id}`}><span>{icon}</span><span className={styles.historyTitle}>{text}</span></a>)}{admin&&<a href="/dashboard/admin"><span>⌘</span><span className={styles.historyTitle}>Admin / Owner Control</span></a>}</div>}</div>
        <div className="sidebar-bottom">
          <button type="button" className="profile-row" onClick={signOut} aria-label={`Sign out (${email})`}>
            <span className="avatar" aria-hidden="true">
              {email.charAt(0).toUpperCase()}
            </span>
            <span className="profile-name" aria-hidden="true">
              {email}
              <small>Sign out</small>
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
      <ShareRouter />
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
