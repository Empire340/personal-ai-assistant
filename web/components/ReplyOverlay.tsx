"use client";

import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { api, savedToken } from "@/lib/api";
import { QUICK_RESPONSE_EVENT, takeSharedText } from "@/lib/shareRouting";

interface PipWindow extends Window { document: Document; close(): void }
interface PipApi { requestWindow(options?: { width?: number; height?: number }): Promise<PipWindow> }
declare global { interface Window { documentPictureInPicture?: PipApi } }
type ReplyResult = { reply?: string };
const tones = ["Like me", "Warm", "Funny", "Short", "Professional"];
function clean(value: string) { return value.replace(/\[[^\]]*\]/g, " ").replace(/\s+([,.;!?])/g, "$1").replace(/[ \t]+/g, " ").trim(); }
function Toggle({ enabled, onChange }: { enabled: boolean; onChange: () => void }) { return <button type="button" className={`overlay-switch ${enabled ? "on" : ""}`} role="switch" aria-checked={enabled} onClick={onChange}><span/></button>; }

export default function ReplyOverlay({ enabled, setEnabled }: { enabled: boolean; setEnabled: (value: boolean) => void }) {
  const [open, setOpen] = useState(false); const [incoming, setIncoming] = useState(""); const [tone, setTone] = useState("Like me"); const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false); const [error, setError] = useState(""); const [notice, setNotice] = useState(""); const [pip, setPip] = useState<PipWindow | null>(null);
  const [pipSupported, setPipSupported] = useState(false);
  useEffect(() => {
    setPipSupported(typeof window !== "undefined" && typeof window.documentPictureInPicture?.requestWindow === "function");
    // Shared text only arrives here after Musk picks Quick response in
    // ShareRouter: stashed before a navigation, or via event in-place.
    const pending = takeSharedText("quick");
    if (pending) { setIncoming(pending); setOpen(true); if (!enabled) setEnabled(true); }
    const onQuick = (event: Event) => { const stashed = takeSharedText("quick"); const text = (event as CustomEvent<string>).detail || stashed; if (text) { setIncoming(text); setOpen(true); setEnabled(true); } };
    window.addEventListener(QUICK_RESPONSE_EVENT, onQuick);
    return () => window.removeEventListener(QUICK_RESPONSE_EVENT, onQuick);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => { if (!pip) return; const onClose = () => setPip(null); pip.addEventListener("pagehide", onClose); return () => pip.removeEventListener("pagehide", onClose); }, [pip]);
  useEffect(() => { if (!pip) return; const source = document; const dest = pip.document; [...source.querySelectorAll('link[rel="stylesheet"], style')].forEach(node => { try { dest.head.appendChild(node.cloneNode(true)); } catch { /* Cross-origin stylesheet access is not required for linked styles. */ } }); dest.body.style.margin = "0"; dest.body.style.background = "#f7f7f7"; }, [pip]);
  async function paste() { setError(""); try { if (!navigator.clipboard?.readText) throw new Error("Clipboard reading is not supported here."); setIncoming(await navigator.clipboard.readText()); setNotice("Pasted from clipboard."); } catch (e) { setError(e instanceof Error ? `Could not read the clipboard: ${e.message}` : "Clipboard access was denied. Paste into the text box instead."); } }
  async function copy() { try { if (!navigator.clipboard?.writeText) throw new Error("Clipboard writing is not supported here."); await navigator.clipboard.writeText(reply); setNotice("Reply copied."); setError(""); } catch (e) { setError(e instanceof Error ? `Could not copy the reply: ${e.message}` : "Could not copy the reply. Select and copy the text instead."); } }
  async function generate() { const token = savedToken(); if (!token) { setError("You’re not signed in. Sign in again to generate a reply."); return; } if (!incoming.trim()) return; setBusy(true); setError(""); setNotice(""); try { const result = await api<ReplyResult>("/reply", { method: "POST", body: JSON.stringify({ incoming, tone }) }, token); setReply(clean(typeof result.reply === "string" ? result.reply : "")); } catch (e) { setError(e instanceof Error ? e.message : "Reply generation failed."); } finally { setBusy(false); } }
  async function popOut() { try { const next = await window.documentPictureInPicture?.requestWindow({ width: 380, height: 560 }); if (next) setPip(next); } catch (e) { setError(e instanceof Error ? `Could not open picture-in-picture: ${e.message}` : "Could not open picture-in-picture."); } }
  if (!enabled) return null;
  const panel = open ? <section className="reply-overlay-panel" aria-label="Reply overlay"><header className="reply-overlay-head"><div><b>Reply Overlay</b><small>Paste a message, shape a reply</small></div><div className="reply-overlay-head-actions">{pipSupported ? <button type="button" onClick={() => void popOut()}>Pop out</button> : <small className="pip-unsupported">Pop-out PiP is not supported in this browser; the in-app overlay still works.</small>}<button type="button" aria-label="Close reply overlay" onClick={() => setOpen(false)}>×</button></div></header><label htmlFor="overlay-incoming">MESSAGE TO REPLY TO</label><textarea id="overlay-incoming" value={incoming} onChange={event => setIncoming(event.target.value)} placeholder="Paste a message from any app…"/><div className="reply-overlay-row"><button type="button" onClick={() => void paste()}>Paste</button><label>Tone<select value={tone} onChange={event => setTone(event.target.value)}>{tones.map(value => <option key={value}>{value}</option>)}</select></label></div><button className="reply-overlay-generate" type="button" disabled={busy || !incoming.trim()} onClick={() => void generate()}>{busy ? "Generating…" : reply ? "Regenerate reply" : "Generate reply"}</button>{error && <p className="reply-overlay-error" role="alert">{error}</p>}{notice && <p className="reply-overlay-notice" role="status">{notice}</p>}{reply && <><label className="reply-overlay-result-label" htmlFor="overlay-reply">YOUR REPLY</label><textarea id="overlay-reply" className="reply-overlay-result" readOnly value={reply}/><div className="reply-overlay-row"><button type="button" onClick={() => void copy()}>Copy</button></div></>}<div className="reply-overlay-row"><button type="button" onClick={() => { setIncoming(""); setReply(""); setError(""); setNotice(""); }}>Clear</button></div></section> : null;
  return <>{open ? <button className="reply-overlay-backdrop" aria-label="Close reply overlay" onClick={() => setOpen(false)}/> : null}<button className="reply-overlay-orb" type="button" aria-label="Open reply overlay" onClick={() => setOpen(value => !value)}><img src="/musk-ai-orb.webp" alt=""/></button>{panel && (pip ? createPortal(panel, pip.document.body) : panel)}</>;
}
