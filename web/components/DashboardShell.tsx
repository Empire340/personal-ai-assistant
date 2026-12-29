"use client";

import { ReactNode, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import Brand from "@/components/Brand";

const nav = [
  ["/dashboard", "⌂", "Home"], ["/dashboard/ai", "✳", "AI Assistant"],
  ["/dashboard/conversations", "◷", "Conversations"], ["/dashboard/studio", "◇", "Studio"], ["/dashboard/settings", "⚙", "Settings"],
];

export default function DashboardShell({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false); const [email, setEmail] = useState("");
  const path = usePathname(); const router = useRouter();
  useEffect(() => { const token = localStorage.getItem("pa_token"); if (!token) router.replace("/sign-in"); else { setEmail(localStorage.getItem("pa_email") || "Your account"); setReady(true); } }, [router]);
  function signOut() { localStorage.removeItem("pa_token"); localStorage.removeItem("pa_email"); router.replace("/sign-in"); }
  if (!ready) return <main className="dashboard-loading"><span className="loader"/> Opening your space…</main>;
  return <div className="dashboard-app"><aside className="sidebar"><Brand compact/><div className="side-label">YOUR WORKSPACE</div><nav>{nav.map(([href, icon, label]) => <a href={href} key={href} className={path === href || (href !== "/dashboard" && path.startsWith(href)) ? "active" : ""}><span>{icon}</span>{label}{href === "/dashboard/ai" && <i/>}</a>)}</nav><div className="sidebar-bottom"><div className="sidebar-note"><span>✧</span><div><b>Your AI, your way.</b><small>A space to think out loud.</small></div></div><button className="profile-row" onClick={signOut}><span className="avatar">{email.charAt(0).toUpperCase()}</span><span className="profile-name">{email}<small>Sign out ↗</small></span><b>···</b></button></div></aside><div className="dash-main"><header className="dash-top"><div className="mobile-brand"><Brand compact/></div><div className="top-greeting">YOUR PERSONAL SPACE</div><div className="top-user"><span className="status-dot"/> Private workspace <span className="avatar avatar-small">{email.charAt(0).toUpperCase()}</span></div></header><main className="dash-content">{children}</main></div><nav className="mobile-nav">{nav.map(([href, icon, label]) => <a key={href} href={href} className={path === href || (href !== "/dashboard" && path.startsWith(href)) ? "active" : ""}><span>{icon}</span><small>{label === "AI Assistant" ? "AI" : label}</small></a>)}</nav></div>;
}
