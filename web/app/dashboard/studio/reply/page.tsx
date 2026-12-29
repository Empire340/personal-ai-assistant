"use client";

import { useState } from "react";
import { api, savedToken } from "@/lib/api";

const tones = ["Like me", "Warm", "Funny", "Short", "Professional"];
export default function ReplyStudioPage() {
  const [incoming, setIncoming] = useState(""); const [tone, setTone] = useState("Like me"); const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false); const [error, setError] = useState(""); const [copied, setCopied] = useState(false);
  async function generate() {
    const token = savedToken(); if (!token) { setError("Please sign in again to generate a reply."); return; }
    setBusy(true); setError(""); setCopied(false);
    try { const result = await api<{ reply: string }>("/reply", { method: "POST", body: JSON.stringify({ incoming, tone }) }, token); setReply(result.reply); }
    catch (e) { setError(e instanceof Error ? e.message : "Reply generation failed."); }
    finally { setBusy(false); }
  }
  return <><div className="page-heading"><div><div className="eyebrow">STUDIO · REPLY</div><h1>Find the <em>right words.</em></h1><p>Paste a message and get a reply in a tone that fits.</p></div><a className="studio-back-link" href="/dashboard/studio">← Studio</a></div>
    <section className="studio-form-panel"><label className="studio-field-label" htmlFor="incoming-message">MESSAGE TO REPLY TO</label><textarea id="incoming-message" className="studio-textarea" value={incoming} onChange={e => setIncoming(e.target.value)} rows={7} placeholder="Paste the message here…"/><div className="studio-field-row"><label className="studio-field-label" htmlFor="reply-tone">TONE</label><select id="reply-tone" className="studio-input" value={tone} onChange={e => setTone(e.target.value)}>{tones.map(item => <option key={item}>{item}</option>)}</select></div><button className="button button-gold studio-generate" onClick={generate} disabled={busy || !incoming.trim()}>{busy ? "Working…" : "Generate reply"}<span>↗</span></button>{error && <p className="studio-error" role="alert">{error}</p>}</section>
    {reply && <section className="studio-form-panel result-panel"><div className="reply-result-head"><h2>Your reply</h2><button className="studio-action-button" onClick={() => navigator.clipboard.writeText(reply).then(() => setCopied(true))}>{copied ? "Copied" : "Copy reply"}</button></div><p className="reply-result">{reply}</p></section>}
  </>;
}
