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
  ["/dashboard/studio/voice", "mic", "Voice Studio"],
  ["/dashboard/studio/reply", "chat", "Smart Reply"],
  ["/dashboard/studio/image", "image", "Image Studio"],
];
const mobileNav: [string, string, string, string?][] = [
  ["/dashboard", "home", "Home"],
  ["/dashboard/ai", "sparkle", "AI", "AI Assistant"],
  ["/dashboard/studio", "studio", "Studio"],
  ["/dashboard/settings", "gear", "Settings"],
];
/* Clean line icons (Precision Black mockup): no emoji icons anywhere
   in navigation. Stroke follows currentColor so active = white. */
function NavIcon({ name }: { name: string }) {
  const paths: Record<string, ReactNode> = {
    home: <path d="M4 11.5 12 4l8 7.5M6.5 10v9.5h11V10M10 19.5v-5h4v5" />,
    sparkle: <path d="M12 3l1.7 5.3L19 10l-5.3 1.7L12 17l-1.7-5.3L5 10l5.3-1.7L12 3Zm6.5 10.5.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8.8-2.2Z" />,
    studio: <><rect x="4" y="4" width="13" height="13" rx="3.5" /><path d="M8 20h9.5A2.5 2.5 0 0 0 20 17.5V8" /></>,
    gear: <><circle cx="12" cy="12" r="3.1" /><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06A1.7 1.7 0 0 0 15 19.4a1.7 1.7 0 0 0-1 1.55V21a2 2 0 1 1-4 0v-.09A1.7 1.7 0 0 0 9 19.4a1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.7 1.7 0 0 0 4.6 15a1.7 1.7 0 0 0-1.55-1H3a2 2 0 1 1 0-4h.09A1.7 1.7 0 0 0 4.6 9a1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.7 1.7 0 0 0 9 4.6a1.7 1.7 0 0 0 1-1.55V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1 1.51 1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.7 1.7 0 0 0 19.4 9c.24.6.86 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1Z" /></>,
    mic: <><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3" /></>,
    chat: <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H9l-5 4v-14.5Z" />,
    image: <><rect x="3.5" y="4.5" width="17" height="15" rx="2.5" /><circle cx="9" cy="10" r="1.8" /><path d="m5 18 5-5 3.5 3.5L17 13l2.5 2.5" /></>,
    clock: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></>,
    admin: <path d="M9 4H6.5A2.5 2.5 0 0 0 4 6.5V9M15 4h2.5A2.5 2.5 0 0 1 20 6.5V9M20 15v2.5a2.5 2.5 0 0 1-2.5 2.5H15M9 20H6.5A2.5 2.5 0 0 1 4 17.5V15M9.5 9.5h5v5h-5z" />,
    user: <><circle cx="12" cy="8" r="3.6" /><path d="M5 20c1.2-3.2 3.8-4.8 7-4.8s5.8 1.6 7 4.8" /></>,
    memory: <path d="M12 3v3M12 18v3M3 12h3M18 12h3M6 6l2 2M16 16l2 2M18 6l-2 2M8 16l-2 2" />,
    overlay: <><rect x="4" y="4" width="16" height="16" rx="3" /><circle cx="15.5" cy="15.5" r="3" /></>,
    appearance: <><circle cx="12" cy="12" r="8.5" /><path d="M12 3.5v17a8.5 8.5 0 0 1 0-17Z" fill="currentColor" stroke="none" /></>,
  };
  return (
    <svg className={styles.navIcon} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {paths[name] || paths.sparkle}
    </svg>
  );
}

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
  const rawPath = usePathname();
  // Static-export routes may carry a trailing slash; normalize so
  // exact-route checks (overlay/header hiding) hold.
  const path = rawPath.replace(/\/+$/, "") || "/";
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
          {matches("Home")&&<a href="/dashboard" className={activeClass("/dashboard")} aria-current={current("/dashboard")}><NavIcon name="home" /><span className="nav-label">Home</span></a>}
          {(matches(aiLabel)||matches("History"))&&<a href="/dashboard/ai" className={activeClass("/dashboard/ai")} aria-current={current("/dashboard/ai")}><NavIcon name="sparkle" /><span className="nav-label">{aiLabel}</span></a>}
          {(matches("History")||matches(aiLabel))&&<div className="history-dropdown"><button type="button" className="history-dropdown-button" aria-expanded={historyOpen} aria-controls="shell-history-panel" onClick={()=>void toggleHistory()}><NavIcon name="clock" /> History <span className={styles.togglePill}>{historyOpen?"Close":"Open"}</span></button>{historyOpen&&<div className="history-dropdown-list" id="shell-history-panel">{historyNote?<p>{historyNote}</p>:historyItems.length?historyItems.filter(m=>m.content.toLowerCase().includes(menuSearch.toLowerCase())).map((m,i)=><button key={m.id??i} type="button" onClick={()=>openHistoryItem(m.content)}><span className={styles.historyTitle}>{m.content}</span><span className={styles.openPill}>Open</span></button>):<p>No past chats yet.</p>}</div>}</div>}
          {studioVisible&&<><div className="muse-menu-label">MORE</div>
          <div className="studio-dropdown"><button type="button" className={`studio-dropdown-button${studioActive?" active":""}`} aria-expanded={studioOpen} aria-controls="shell-studio-panel" onClick={()=>setStudioOpen(!studioOpen)}><NavIcon name="studio" /> Studio <span className={styles.togglePill}>{studioOpen?"Close":"Open"}</span></button>{studioOpen&&<div className="studio-dropdown-list" id="shell-studio-panel">{visibleStudioLinks.map(([href,icon,label])=><a key={label} href={href} className={activeClass(href)} aria-current={current(href)}><NavIcon name={icon} /><span className={styles.historyTitle}>{label}</span></a>)}</div>}</div></>}
        </nav>
        <div className="settings-bar"><button type="button" aria-expanded={settingsOpen} onClick={()=>setSettingsOpen(!settingsOpen)}><NavIcon name="gear" /> Settings <span className={styles.togglePill}>{settingsOpen?"Close":"Open"}</span></button>{settingsOpen&&<div className="settings-bar-list">{[["profile","user","Personal Profile"],["memory","memory","Memory"],["overlay","overlay","Overlay / PiP"],["voices","mic","Voices"],["appearance","appearance","Appearance"],].filter(([, ,l])=>l.toLowerCase().includes(menuSearch.toLowerCase())).map(([id,icon,text])=><a key={id} href={`/dashboard/settings#${id}`}><NavIcon name={icon} /><span className={styles.historyTitle}>{text}</span></a>)}{admin&&<a href="/dashboard/admin"><NavIcon name="admin" /><span className={styles.historyTitle}>Admin / Owner Control</span></a>}</div>}</div>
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
        <header className="dash-top" style={path === "/dashboard/studio/voice" ? { display: "none" } : undefined}>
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
        {[...mobileNav, ...(admin ? [["/dashboard/admin", "admin", "Admin"] as [string, string, string]] : [])].map(
          ([href, icon, label, fullLabel]) => (
            <a
              key={href}
              href={href}
              className={activeClass(href)}
              aria-current={current(href)}
              aria-label={fullLabel}
            >
              <NavIcon name={icon} />
              <small aria-hidden={fullLabel ? true : undefined}>{label}</small>
            </a>
          ),
        )}
      </nav>

      {/* No floating overlay orb over the plain chat composer. */}
      <ShareRouter />
      {!aiActive && path !== "/dashboard/studio/voice" && <ReplyOverlay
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
