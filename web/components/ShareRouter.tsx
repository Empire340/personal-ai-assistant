"use client";

import { useEffect, useState } from "react";
import {
  QUICK_RESPONSE_EVENT, hasSharedParams, parseSharedText, stashSharedText,
} from "@/lib/shareRouting";


/* Premium blended share list: noticeable rows, bold Open pills, icon
   tiles, theme-aware surfaces. No little arrows, no rings — focus is a
   soft glow. Scoped here so globals/homepage stay untouched. */
const premiumStyles = `
.share-router.premium-list{background:linear-gradient(155deg,var(--theme-surface2,#fbf3f0),var(--theme-surface,#fffdfb) 55%,var(--theme-bg3,#f6eefc))!important;color:var(--theme-text,#2a1a16)!important;border:1px solid var(--theme-border,#f0ddd6)!important;border-radius:26px;box-shadow:0 26px 70px var(--theme-shadow,rgba(90,30,20,.22))}
.share-router.premium-list .eyebrow{color:var(--theme-accent,#e10600)!important;font:800 11px Arial,Helvetica,sans-serif;letter-spacing:.18em}
.share-router.premium-list h2{color:var(--theme-text,#2a1a16)}
.share-router.premium-list .share-router-text{background:linear-gradient(145deg,var(--theme-surface,#fffdfb),var(--theme-soft,#fff1ea))!important;color:var(--theme-text,#2a1a16)!important;border:1px solid var(--theme-border,#f0ddd6)!important;border-radius:17px;font-weight:600;box-shadow:0 8px 22px var(--theme-shadow,rgba(90,30,20,.10))}
.share-router.premium-list .share-router-choice{display:grid;grid-template-columns:54px minmax(0,1fr) auto;align-items:center;gap:14px;padding:15px;border:1px solid var(--theme-border,#f0ddd6)!important;border-radius:20px;background:linear-gradient(145deg,var(--theme-surface,#fffdfb),var(--theme-soft,#fff1ea))!important;color:var(--theme-text,#2a1a16)!important;box-shadow:0 10px 26px var(--theme-shadow,rgba(90,30,20,.12));-webkit-tap-highlight-color:transparent}
.share-router.premium-list .share-router-choice:hover{transform:translateY(-1px);box-shadow:0 14px 32px var(--theme-shadow,rgba(90,30,20,.16)),0 0 14px var(--theme-soft,#fff1ea)}
.share-router.premium-list .share-router-choice:focus-visible,.share-router.premium-list .share-router-dismiss:focus-visible{outline:none;box-shadow:0 0 0 4px var(--theme-soft,#fff1ea),0 12px 30px var(--theme-shadow,rgba(90,30,20,.16))}
.share-router.premium-list .sr-icon{display:grid;place-items:center;width:54px;height:54px;border:1px solid var(--theme-border,#f0ddd6);border-radius:17px;background:linear-gradient(145deg,var(--theme-surface,#fffdfb),var(--theme-bg3,#f6eefc));box-shadow:0 7px 18px var(--theme-shadow,rgba(90,30,20,.14));font-size:27px;line-height:1}
.share-router.premium-list .sr-text{display:grid;gap:3px;min-width:0}
.share-router.premium-list .sr-text b{font-size:17.5px;font-weight:800;line-height:1.25}
.share-router.premium-list .sr-text small{color:var(--theme-muted,#6f5a54);font-size:13px;font-weight:600;line-height:1.4;opacity:1}
.share-router.premium-list .sr-open{border-radius:999px;padding:9px 15px;background:linear-gradient(135deg,var(--theme-accent,#e10600),var(--theme-accent2,#ff7a66));color:var(--theme-on-accent,#fff);font:800 12px Arial,Helvetica,sans-serif;letter-spacing:.06em;box-shadow:0 7px 18px var(--theme-shadow,rgba(90,30,20,.16))}
.share-router.premium-list .share-router-dismiss{display:block;margin:6px auto 0;padding:10px 20px;border:1px solid var(--theme-border,#f0ddd6);border-radius:999px;background:var(--theme-surface,#fffdfb);color:var(--theme-accent,#e10600);font:800 13px Arial,Helvetica,sans-serif;letter-spacing:.04em;box-shadow:0 6px 16px var(--theme-shadow,rgba(90,30,20,.10));cursor:pointer}
@media(max-width:430px){.share-router.premium-list{padding:20px 16px}.share-router.premium-list .share-router-choice{grid-template-columns:48px minmax(0,1fr) auto;gap:11px;padding:13px}.share-router.premium-list .sr-icon{width:48px;height:48px;border-radius:15px;font-size:24px}.share-router.premium-list .sr-open{padding:8px 12px}}
@media(prefers-reduced-motion:reduce){.share-router.premium-list .share-router-choice{transition:none}.share-router.premium-list .share-router-choice:hover{transform:none}}
`;

/** Landing for text shared into Musk AI. Musk picks where it goes:
 *  Quick response (draft a reply to it) or Chat with T-Wise (talk about
 *  it). The shared text is preserved exactly until he picks. */
export default function ShareRouter() {
  const [shared, setShared] = useState("");

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (!hasSharedParams(params)) return;
    const text = parseSharedText(params);
    ["title", "text", "url"].forEach((key) => params.delete(key));
    const query = params.toString();
    window.history.replaceState(
      window.history.state, "",
      `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`,
    );
    if (text) setShared(text);
  }, []);

  if (!shared) return null;

  function pickQuick() {
    stashSharedText("quick", shared);
    setShared("");
    if (window.location.pathname !== "/dashboard") {
      window.location.assign("/dashboard");
      return;
    }
    window.dispatchEvent(new CustomEvent(QUICK_RESPONSE_EVENT, { detail: shared }));
  }

  function pickChat() {
    stashSharedText("chat", shared);
    setShared("");
    window.location.assign("/dashboard/ai");
  }

  return (
    <>
      <style>{premiumStyles}</style>
      <button className="share-router-backdrop" aria-label="Dismiss shared text" onClick={() => setShared("")} />
      <section className="share-router premium-list" role="dialog" aria-modal="true" aria-label="Where should this go?">
        <div className="eyebrow">SHARED TO MUSK AI</div>
        <h2>Where should this go?</h2>
        <blockquote className="share-router-text">{shared}</blockquote>
        <button type="button" className="share-router-choice share-router-quick" onClick={pickQuick}>
          <span className="sr-icon" aria-hidden="true">⚡</span>
          <span className="sr-text"><b>Quick response</b><small>Draft a reply to this message</small></span>
          <span className="sr-open">Open</span>
        </button>
        <button type="button" className="share-router-choice share-router-chat" onClick={pickChat}>
          <span className="sr-icon" aria-hidden="true"><img src="/musk-ai-orb.webp" alt="" width={547} height={485} style={{ width: 30, height: 30, objectFit: "contain" }} /></span>
          <span className="sr-text"><b>Chat with T-Wise</b><small>Talk about this with your AI</small></span>
          <span className="sr-open">Open</span>
        </button>
        <button type="button" className="share-router-dismiss" onClick={() => setShared("")}>Not now</button>
      </section>
    </>
  );
}
