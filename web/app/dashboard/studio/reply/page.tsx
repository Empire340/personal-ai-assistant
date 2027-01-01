"use client";

import { useState } from "react";
import { api, savedToken } from "@/lib/api";

const tones = ["Like me", "Warm", "Funny", "Short", "Professional"];

/** Premium blended tone list in every theme: noticeable theme-aware
 *  panels with a bold Selected pill — no little arrows, no plain
 *  native select list, no rings. */
const backPill: React.CSSProperties = { display: "inline-flex", alignItems: "center", minHeight: 48, padding: "10px 18px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 999, background: "linear-gradient(135deg,var(--theme-surface,#fffdfb),var(--theme-soft,#fff1ea))", color: "var(--theme-text,#2a1a16)", fontWeight: 800, fontSize: 15, textDecoration: "none", boxShadow: "0 8px 20px var(--theme-shadow,rgba(90,30,20,.12))" };
const tonePanel: React.CSSProperties = { marginTop: 8, padding: "14px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 24, background: "linear-gradient(145deg,var(--theme-surface2,#fbf3f0),var(--theme-surface,#fffdfb) 55%,var(--theme-bg3,#f6eefc))", boxShadow: "0 14px 36px var(--theme-shadow,rgba(90,30,20,.14))", color: "var(--theme-text,#2a1a16)" };
const toneRow = (selected: boolean): React.CSSProperties => ({ width: "100%", minHeight: 58, display: "flex", alignItems: "center", gap: 12, padding: "12px 14px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 18, background: selected ? "linear-gradient(135deg,var(--theme-soft,#fff1ea),var(--theme-bg3,#f6eefc))" : "linear-gradient(135deg,var(--theme-surface,#fffdfb),var(--theme-surface2,#fbf3f0))", boxShadow: "0 8px 22px var(--theme-shadow,rgba(90,30,20,.10))", color: "var(--theme-text,#2a1a16)", cursor: "pointer", textAlign: "left", fontFamily: "inherit", fontSize: 16, fontWeight: selected ? 800 : 650 });
const selectedPill: React.CSSProperties = { marginLeft: "auto", flex: "0 0 auto", borderRadius: 999, padding: "7px 12px", background: "var(--theme-selected-bg,linear-gradient(135deg,var(--theme-accent,#e10600),var(--theme-accent2,#ff7a66)))", color: "var(--theme-selected-fg,var(--theme-on-accent,#fff))", fontSize: 12, fontWeight: 800 };

export default function SmartReplyPage() {
  const [incoming, setIncoming] = useState(""); const [tone, setTone] = useState("Like me"); const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false); const [error, setError] = useState(""); const [copied, setCopied] = useState(false);
  async function generate() {
    const token = savedToken(); if (!token) { setError("Please sign in again to generate a reply."); return; }
    setBusy(true); setError(""); setCopied(false);
    try { const result = await api<{ reply: string }>("/reply", { method: "POST", body: JSON.stringify({ incoming, tone }) }, token); setReply(result.reply); }
    catch (e) { setError(e instanceof Error ? e.message : "Reply generation failed."); }
    finally { setBusy(false); }
  }
  return <><div className="page-heading"><div><div className="eyebrow">STUDIO · SMART REPLY</div><h1>Smart <em>Reply.</em></h1><p>Find the right words. Paste a message and get a reply in a tone that fits.</p></div><a className="studio-back-link" style={backPill} href="/dashboard/studio">Studio</a></div>
    <section className="studio-form-panel"><label className="studio-field-label" htmlFor="incoming-message">MESSAGE TO REPLY TO</label><textarea id="incoming-message" className="studio-textarea" value={incoming} onChange={e => setIncoming(e.target.value)} rows={7} placeholder="Paste the message here…"/>
      <span className="studio-field-label" id="reply-tone-label" style={{ color: "var(--theme-muted,#6f5a54)" }}>TONE</span>
      <div style={tonePanel}>
        <div role="radiogroup" aria-labelledby="reply-tone-label" style={{ display: "grid", gap: 10 }}>
          {tones.map(item => <button key={item} type="button" role="radio" aria-checked={tone === item}
            style={toneRow(tone === item)} onClick={() => setTone(item)}>
            <span>{item}</span>
            {tone === item && <span style={selectedPill}>Selected</span>}
          </button>)}
        </div>
      </div>
      <button className="button button-gold studio-generate" onClick={generate} disabled={busy || !incoming.trim()}>{busy ? "Working…" : "Generate reply"}</button>{error && <p style={{ marginTop: 12, padding: "13px 15px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 18, background: "linear-gradient(135deg,var(--theme-soft,#fff1ea),var(--theme-surface,#fffdfb))", color: "var(--theme-text,#2a1a16)", fontSize: 14.5, fontWeight: 650, lineHeight: 1.55 }} role="alert">{error}</p>}</section>
    {reply && <section className="studio-form-panel result-panel"><div className="reply-result-head"><h2>Your reply</h2><button className="studio-action-button" onClick={() => navigator.clipboard.writeText(reply).then(() => setCopied(true))}>{copied ? "Copied" : "Copy reply"}</button></div><p className="reply-result">{reply}</p></section>}
  </>;
}
