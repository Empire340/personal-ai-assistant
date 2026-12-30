"use client";

import { useEffect, useState } from "react";
import {
  QUICK_RESPONSE_EVENT, hasSharedParams, parseSharedText, stashSharedText,
} from "@/lib/shareRouting";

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
      <button className="share-router-backdrop" aria-label="Dismiss shared text" onClick={() => setShared("")} />
      <section className="share-router" role="dialog" aria-modal="true" aria-label="Where should this go?">
        <div className="eyebrow">SHARED TO MUSK AI</div>
        <h2>Where should this go?</h2>
        <blockquote className="share-router-text">{shared}</blockquote>
        <button type="button" className="share-router-choice share-router-quick" onClick={pickQuick}>
          <span aria-hidden="true">⚡</span>
          <span><b>Quick response</b><small>Draft a reply to this message</small></span>
        </button>
        <button type="button" className="share-router-choice share-router-chat" onClick={pickChat}>
          <span aria-hidden="true">🤖</span>
          <span><b>Chat with T-Wise</b><small>Talk about this with your AI</small></span>
        </button>
        <button type="button" className="share-router-dismiss" onClick={() => setShared("")}>Not now</button>
      </section>
    </>
  );
}
