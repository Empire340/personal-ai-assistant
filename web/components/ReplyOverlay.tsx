"use client";

import { PointerEvent as ReactPointerEvent, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, savedToken } from "@/lib/api";
import { QUICK_RESPONSE_EVENT, takeSharedText } from "@/lib/shareRouting";

interface PipWindow extends Window { document: Document; close(): void }
interface PipApi { requestWindow(options?: { width?: number; height?: number }): Promise<PipWindow> }
declare global { interface Window { documentPictureInPicture?: PipApi } }
type ReplyResult = { reply?: string };
const tones = ["Like me", "Warm", "Funny", "Short", "Professional"];
function clean(value: string) { return value.replace(/\[[^\]]*\]/g, " ").replace(/\s+([,.;!?])/g, "$1").replace(/[ \t]+/g, " ").trim(); }

/* Premium blended overlay list: noticeable rows, bold Open/Close and
   Selected pills, theme-aware surfaces in all five themes. The tone
   picker is a real list, not a plain native select with a little
   arrow. No rings — focus is a soft glow. Scoped here so
   globals/homepage stay untouched; the style travels into PiP. */
const premiumStyles = `
.reply-overlay-panel.premium-list{background:linear-gradient(155deg,var(--theme-surface2,#fbf3f0),var(--theme-surface,#fffdfb) 55%,var(--theme-bg3,#f6eefc))!important;color:var(--theme-text,#2a1a16)!important;border:1px solid var(--theme-border,#f0ddd6)!important;border-radius:25px;box-shadow:0 24px 64px var(--theme-shadow,rgba(90,30,20,.22));font-family:Arial,Helvetica,sans-serif}
.reply-overlay-panel.premium-list .reply-overlay-head b{font:800 21px Georgia,"Times New Roman",serif;color:var(--theme-text,#2a1a16)}
.reply-overlay-panel.premium-list .reply-overlay-head small{color:var(--theme-muted,#6f5a54);font-size:13px;font-weight:600}
.reply-overlay-panel.premium-list .ro-pill,.reply-overlay-panel.premium-list .reply-overlay-row>button{border:1px solid var(--theme-border,#f0ddd6)!important;border-radius:999px!important;background:var(--theme-surface,#fffdfb)!important;color:var(--theme-accent,#e10600)!important;padding:9px 15px!important;font:800 12.5px Arial,Helvetica,sans-serif!important;letter-spacing:.04em;white-space:nowrap;box-shadow:0 6px 16px var(--theme-shadow,rgba(90,30,20,.10));cursor:pointer;-webkit-tap-highlight-color:transparent}
.reply-overlay-panel.premium-list .reply-overlay-head-actions{flex:0 0 auto}
.reply-overlay-panel.premium-list .ro-pill:hover,.reply-overlay-panel.premium-list .reply-overlay-row>button:hover{box-shadow:0 8px 20px var(--theme-shadow,rgba(90,30,20,.14)),0 0 12px var(--theme-soft,#fff1ea)}
.reply-overlay-panel.premium-list button:focus-visible,.reply-overlay-panel.premium-list textarea:focus-visible{outline:none;box-shadow:0 0 0 4px var(--theme-soft,#fff1ea),0 10px 24px var(--theme-shadow,rgba(90,30,20,.14))}
.reply-overlay-panel.premium-list>label{color:var(--theme-accent,#e10600)!important;font:800 11px Arial,Helvetica,sans-serif!important;letter-spacing:.16em}
.reply-overlay-panel.premium-list>textarea{border:1px solid var(--theme-border,#f0ddd6)!important;border-radius:17px!important;background:linear-gradient(145deg,var(--theme-surface,#fffdfb),var(--theme-soft,#fff1ea))!important;color:var(--theme-text,#2a1a16)!important;padding:13px 15px!important;font:600 14.5px/1.55 Arial,Helvetica,sans-serif!important;box-shadow:0 8px 22px var(--theme-shadow,rgba(90,30,20,.09))}
.reply-overlay-panel.premium-list>textarea::placeholder{color:var(--theme-muted,#6f5a54)}
.reply-overlay-panel.premium-list .reply-overlay-generate{border:0!important;border-radius:999px!important;background:linear-gradient(135deg,var(--theme-accent,#e10600),var(--theme-accent2,#ff7a66))!important;color:var(--theme-on-accent,#fff)!important;padding:14px 18px!important;font:800 15px Arial,Helvetica,sans-serif!important;letter-spacing:.03em;box-shadow:0 10px 26px var(--theme-shadow,rgba(90,30,20,.18)),0 0 14px var(--theme-soft,#fff1ea);cursor:pointer}
.reply-overlay-panel.premium-list .reply-overlay-generate:disabled{opacity:1;filter:saturate(.55)}
.reply-overlay-panel.premium-list .reply-overlay-error,.reply-overlay-panel.premium-list .reply-overlay-notice{border:1px solid var(--theme-border,#f0ddd6);border-radius:15px;background:linear-gradient(135deg,var(--theme-surface,#fffdfb),var(--theme-soft,#fff1ea))!important;color:var(--theme-text,#2a1a16)!important;padding:11px 14px;font-size:13px;font-weight:600;line-height:1.5}
.reply-overlay-panel.premium-list .ro-tone{margin-top:11px;border:1px solid var(--theme-border,#f0ddd6);border-radius:19px;background:linear-gradient(145deg,var(--theme-surface,#fffdfb),var(--theme-soft,#fff1ea));box-shadow:0 9px 24px var(--theme-shadow,rgba(90,30,20,.10));overflow:hidden}
.reply-overlay-panel.premium-list .ro-tone-head{display:grid;grid-template-columns:44px minmax(0,1fr) auto;align-items:center;gap:12px;width:100%;min-height:68px;padding:11px 13px;border:0;background:transparent;color:var(--theme-text,#2a1a16);text-align:left;cursor:pointer;-webkit-tap-highlight-color:transparent}
.reply-overlay-panel.premium-list .ro-tone-icon{display:grid;place-items:center;width:44px;height:44px;border:1px solid var(--theme-border,#f0ddd6);border-radius:15px;background:linear-gradient(145deg,var(--theme-surface,#fffdfb),var(--theme-bg3,#f6eefc));box-shadow:0 7px 18px var(--theme-shadow,rgba(90,30,20,.13));font-size:23px}
.reply-overlay-panel.premium-list .ro-tone-text{display:grid;gap:2px;min-width:0}
.reply-overlay-panel.premium-list .ro-tone-text b{font-size:16px;font-weight:800;line-height:1.3}
.reply-overlay-panel.premium-list .ro-tone-text small{color:var(--theme-muted,#6f5a54);font-size:12.5px;font-weight:600}
.reply-overlay-panel.premium-list .ro-open{border-radius:999px;padding:8px 14px;background:linear-gradient(135deg,var(--theme-accent,#e10600),var(--theme-accent2,#ff7a66));color:var(--theme-on-accent,#fff);font:800 12px Arial,Helvetica,sans-serif;letter-spacing:.06em;box-shadow:0 7px 18px var(--theme-shadow,rgba(90,30,20,.15))}
.reply-overlay-panel.premium-list .ro-tone-list{display:grid;gap:9px;padding:2px 12px 13px}
.reply-overlay-panel.premium-list .ro-tone-option{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:12px;width:100%;min-height:56px;padding:10px 13px;border:1px solid var(--theme-border,#f0ddd6);border-radius:16px;background:linear-gradient(135deg,var(--theme-surface,#fffdfb),var(--theme-soft,#fff1ea));color:var(--theme-text,#2a1a16);text-align:left;cursor:pointer;box-shadow:0 7px 19px var(--theme-shadow,rgba(90,30,20,.09));-webkit-tap-highlight-color:transparent}
.reply-overlay-panel.premium-list .ro-tone-option b{font-size:15.5px;font-weight:800}
.reply-overlay-panel.premium-list .ro-tone-option.selected{background:linear-gradient(145deg,var(--theme-soft,#fff1ea),var(--theme-bg3,#f6eefc));box-shadow:0 10px 26px var(--theme-shadow,rgba(90,30,20,.14)),0 0 14px var(--theme-soft,#fff1ea)}
.reply-overlay-panel.premium-list .ro-state{border-radius:999px;padding:7px 12px;border:1px solid var(--theme-border,#f0ddd6);background:var(--theme-surface,#fffdfb);color:var(--theme-accent,#e10600);font:800 11.5px Arial,Helvetica,sans-serif;letter-spacing:.05em;white-space:nowrap}
.reply-overlay-panel.premium-list .ro-tone-option.selected .ro-state{border-color:transparent;background:linear-gradient(135deg,var(--theme-accent,#e10600),var(--theme-accent2,#ff7a66));color:var(--theme-on-accent,#fff)}
@media(prefers-reduced-motion:reduce){.reply-overlay-panel.premium-list *{transition:none!important}}
`;

export default function ReplyOverlay({ enabled, setEnabled }: { enabled: boolean; setEnabled: (value: boolean) => void }) {
  const [open, setOpen] = useState(false);
  const [incoming, setIncoming] = useState("");
  const [tone, setTone] = useState("Like me");
  const [toneOpen, setToneOpen] = useState(false);
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [pip, setPip] = useState<PipWindow | null>(null);
  const [pipSupported, setPipSupported] = useState(false);
  const [orbPos, setOrbPos] = useState<{x:number;y:number}|null>(null);
  const [panelPos, setPanelPos] = useState<{x:number;y:number}|null>(null);
  const dragRef = useRef<{kind:"orb"|"panel";id:number;startX:number;startY:number;originX:number;originY:number;moved:boolean;lastPos:{x:number;y:number}|null}|null>(null);
  const suppressClickRef = useRef(false);
  const orbRef = useRef<HTMLButtonElement|null>(null);
  const panelRef = useRef<HTMLElement|null>(null);

  useEffect(() => {
    try {
      const orb = JSON.parse(localStorage.getItem("pa_overlay_orb_pos_v2") || "null");
      const panel = JSON.parse(localStorage.getItem("pa_overlay_panel_pos_v2") || "null");
      const valid = (pos:any) => pos && Number.isFinite(pos.x) && Number.isFinite(pos.y) && pos.x >= 8 && pos.y >= 8 && pos.x <= window.innerWidth - 40 && pos.y <= window.innerHeight - 40;
      if (valid(orb)) setOrbPos(orb); else localStorage.removeItem("pa_overlay_orb_pos_v2");
      if (valid(panel)) setPanelPos(panel); else localStorage.removeItem("pa_overlay_panel_pos_v2");
    } catch { /* default floating position */ }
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

  useEffect(() => {
    if (!pip) return;
    const source = document; const dest = pip.document;
    [...source.querySelectorAll('link[rel="stylesheet"], style')].forEach(node => { try { dest.head.appendChild(node.cloneNode(true)); } catch { /* Cross-origin stylesheet access is not required for linked styles. */ } });
    // Theme-aware PiP backdrop: match whichever of the five themes is live.
    const themeBg = getComputedStyle(document.documentElement).getPropertyValue("--theme-bg").trim();
    dest.documentElement.dataset.theme = document.documentElement.dataset.theme || "premium";
    dest.body.style.margin = "0";
    dest.body.style.background = themeBg || "#fff8f3";
  }, [pip]);

  function clampPos(x:number,y:number,width:number,height:number) {
    return { x: Math.min(Math.max(8,x), Math.max(8,window.innerWidth-width-8)), y: Math.min(Math.max(8,y), Math.max(8,window.innerHeight-height-8)) };
  }
  function beginDrag(kind:"orb"|"panel", event:ReactPointerEvent<HTMLElement>) {
    if ((event.target as HTMLElement).closest("button") && kind === "panel") return;
    const el = kind === "orb" ? orbRef.current : panelRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    dragRef.current = {kind,id:event.pointerId,startX:event.clientX,startY:event.clientY,originX:rect.left,originY:rect.top,moved:false,lastPos:null};
    event.currentTarget.setPointerCapture?.(event.pointerId);
    const move = (e: PointerEvent) => moveDrag(e as unknown as ReactPointerEvent<HTMLElement>);
    const up = (e: PointerEvent) => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); window.removeEventListener("pointercancel", up); endDrag(e as unknown as ReactPointerEvent<HTMLElement>); };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up); window.addEventListener("pointercancel", up);
  }
  function moveDrag(event:ReactPointerEvent<HTMLElement>) {
    const drag = dragRef.current;
    if (!drag || drag.id !== event.pointerId) return;
    const dx = event.clientX-drag.startX, dy = event.clientY-drag.startY;
    if (Math.abs(dx)+Math.abs(dy) > 6) drag.moved = true;
    if (!drag.moved) return;
    event.preventDefault();
    const el = drag.kind === "orb" ? orbRef.current : panelRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const next = clampPos(drag.originX+dx,drag.originY+dy,rect.width,rect.height);
    drag.lastPos = next;
    if (drag.kind === "orb") setOrbPos(next); else setPanelPos(next);
  }
  function endDrag(event:ReactPointerEvent<HTMLElement>) {
    const drag = dragRef.current;
    if (!drag || drag.id !== event.pointerId) return;
    if (drag.moved) {
      suppressClickRef.current = true;
      const el = drag.kind === "orb" ? orbRef.current : panelRef.current;
      const rect = el?.getBoundingClientRect();
      // Some browsers/automation report pointerup at 0,0; never let that
      // teleport the orb/panel to the top-left. Keep the last move position.
      const pos = drag.lastPos ?? clampPos(drag.originX+event.clientX-drag.startX,drag.originY+event.clientY-drag.startY,rect?.width||52,rect?.height||52);
      if (drag.kind === "orb") setOrbPos(pos); else setPanelPos(pos);
      localStorage.setItem(drag.kind === "orb" ? "pa_overlay_orb_pos_v2" : "pa_overlay_panel_pos_v2", JSON.stringify(pos));
      window.setTimeout(() => { suppressClickRef.current = false; }, 0);
    }
    dragRef.current = null;
  }
  async function paste() { setError(""); try { if (!navigator.clipboard?.readText) throw new Error("Clipboard reading is not supported here."); setIncoming(await navigator.clipboard.readText()); setNotice("Pasted from clipboard."); } catch (e) { setError(e instanceof Error ? `Could not read the clipboard: ${e.message}` : "Clipboard access was denied. Paste into the text box instead."); } }
  async function copy() { try { if (!navigator.clipboard?.writeText) throw new Error("Clipboard writing is not supported here."); await navigator.clipboard.writeText(reply); setNotice("Reply copied."); setError(""); } catch (e) { setError(e instanceof Error ? `Could not copy the reply: ${e.message}` : "Could not copy the reply. Select and copy the text instead."); } }
  async function generate() { const token = savedToken(); if (!token) { setError("You’re not signed in. Sign in again to generate a reply."); return; } if (!incoming.trim()) return; setBusy(true); setError(""); setNotice(""); try { const result = await api<ReplyResult>("/reply", { method: "POST", body: JSON.stringify({ incoming, tone }) }, token); setReply(clean(typeof result.reply === "string" ? result.reply : "")); } catch (e) { setError(e instanceof Error ? e.message : "Reply generation failed."); } finally { setBusy(false); } }
  async function popOut() { try { const next = await window.documentPictureInPicture?.requestWindow({ width: 380, height: 560 }); if (next) setPip(next); } catch (e) { setError(e instanceof Error ? `Could not open picture-in-picture: ${e.message}` : "Could not open picture-in-picture."); } }

  if (!enabled) return null;

  const panel = open ? (
    <section ref={panelRef} className="reply-overlay-panel premium-list" role="dialog" aria-label="Smart Reply overlay" style={panelPos && !pip ? {left:panelPos.x,top:panelPos.y,right:"auto",bottom:"auto"} : undefined}>
      <style>{premiumStyles}</style>
      <header className="reply-overlay-head" style={{cursor:"grab",touchAction:"none"}} title="Drag to move" onPointerDown={e=>beginDrag("panel",e)} onPointerMove={moveDrag} onPointerUp={endDrag} onPointerCancel={endDrag}>
        <div><b>Smart Reply</b><small>Drag to move · Paste a message, shape a reply</small></div>
        <div className="reply-overlay-head-actions">
          {pipSupported && <button type="button" className="ro-pill" onClick={() => void popOut()}>Pop out</button>}
          <button type="button" className="ro-pill" aria-label="Close Smart Reply overlay" onClick={() => setOpen(false)}>Close</button>
        </div>
      </header>
      <label htmlFor="overlay-incoming">MESSAGE TO REPLY TO</label>
      <textarea id="overlay-incoming" value={incoming} onChange={event => setIncoming(event.target.value)} placeholder="Paste a message from any app…" />
      <div className="reply-overlay-row">
        <button type="button" onClick={() => void paste()}>Paste</button>
      </div>
      <div className="ro-tone">
        <button type="button" className="ro-tone-head" aria-expanded={toneOpen} aria-controls="overlay-tone-list" onClick={() => setToneOpen(value => !value)}>
          <span className="ro-tone-icon" aria-hidden="true">🎚️</span>
          <span className="ro-tone-text"><b>Tone — {tone}</b><small>How your reply should sound</small></span>
          <span className="ro-open">{toneOpen ? "Close" : "Open"}</span>
        </button>
        {toneOpen && (
          <div className="ro-tone-list" id="overlay-tone-list" role="listbox" aria-label="Reply tone">
            {tones.map(value => (
              <button key={value} type="button" role="option" aria-selected={tone === value}
                className={`ro-tone-option${tone === value ? " selected" : ""}`}
                onClick={() => { setTone(value); setToneOpen(false); }}>
                <b>{value}</b>
                <span className="ro-state">{tone === value ? "✓ Selected" : "Tap to use"}</span>
              </button>
            ))}
          </div>
        )}
      </div>
      <button className="reply-overlay-generate" type="button" disabled={busy || !incoming.trim()} onClick={() => void generate()}>
        {busy ? "Generating…" : reply ? "Regenerate reply" : "Generate reply"}
      </button>
      {error && <p className="reply-overlay-error" role="alert">{error}</p>}
      {notice && <p className="reply-overlay-notice" role="status">{notice}</p>}
      {reply && <>
        <label className="reply-overlay-result-label" htmlFor="overlay-reply">YOUR REPLY</label>
        <textarea id="overlay-reply" className="reply-overlay-result" readOnly value={reply} />
        <div className="reply-overlay-row"><button type="button" onClick={() => void copy()}>Copy</button></div>
      </>}
      <div className="reply-overlay-row">
        <button type="button" onClick={() => { setIncoming(""); setReply(""); setError(""); setNotice(""); }}>Clear</button>
      </div>
    </section>
  ) : null;

  return <>
    {open ? <button className="reply-overlay-backdrop" aria-label="Close Smart Reply overlay" onClick={() => setOpen(false)} /> : null}
    <button ref={orbRef} className={`reply-overlay-orb${open ? " is-open" : ""}`} type="button" aria-expanded={open} aria-haspopup="dialog" aria-label={open ? "Close Smart Reply overlay" : "Open Smart Reply overlay"} title="Drag to move" style={{touchAction:"none",cursor:"grab",...(orbPos ? {left:orbPos.x,top:orbPos.y,right:"auto",bottom:"auto"} : {})}} onPointerDown={e=>beginDrag("orb",e)} onPointerMove={moveDrag} onPointerUp={endDrag} onPointerCancel={endDrag} onClick={() => { if (!suppressClickRef.current) setOpen(value => !value); }}>
      <img src="/musk-ai-orb.webp" alt="" draggable={false} />
    </button>
    {panel && (pip ? createPortal(panel, pip.document.body) : panel)}
  </>;
}
