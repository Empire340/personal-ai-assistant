"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { api, savedToken } from "@/lib/api";

type ChatMessage = { role: "user" | "assistant"; content: string };
const ideas = ["Help me think through a big decision", "Write this in my voice", "What should I focus on today?"];
export default function AIPage() {
  const [messages, setMessages] = useState<ChatMessage[]>([]); const [input, setInput] = useState(""); const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => { const prompt = localStorage.getItem("pa_prompt"); if (prompt) { setInput(prompt); localStorage.removeItem("pa_prompt"); } }, []);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, busy]);
  async function send(event?: FormEvent, text = input) {
    event?.preventDefault(); const message = text.trim(); if (!message || busy) return;
    const token = savedToken(); if (!token) return;
    setInput(""); setError(""); setMessages(prev => [...prev, { role: "user", content: message }]); setBusy(true);
    try { const result = await api<{ reply: string; provider: string; recalled: { id: string; text: string }[] }>("/chat", { method: "POST", body: JSON.stringify({ message }) }, token); setMessages(prev => [...prev, { role: "assistant", content: result.reply }]); }
    catch (e) { setError(e instanceof Error ? e.message : "Your message could not be sent."); }
    finally { setBusy(false); }
  }
  return <div className="chat-page"><div className="chat-heading"><div><div className="eyebrow">A THOUGHT PARTNER THAT GETS TO KNOW YOU</div><h1>Let’s <em>think.</em></h1><p>Start anywhere. We can figure out the shape of it together.</p></div><div className="chat-status"><span className="status-dot"/> PERSONAL AI</div></div><div className="chat-workspace"><div className="chat-thread">{messages.length === 0 ? <div className="chat-welcome"><div className="welcome-orb">✳</div><h2>What’s on your mind?</h2><p>Bring the big question, the small detail, or the thought you haven’t quite found words for yet.</p><div className="suggestions">{ideas.map((idea, i) => <button key={idea} onClick={() => send(undefined, idea)}><span>0{i + 1}</span>{idea}<b>↗</b></button>)}</div></div> : <div className="message-list">{messages.map((m, i) => <div className={`chat-message ${m.role}`} key={i}><span className="message-avatar">{m.role === "assistant" ? "✳" : "YOU"}</span><div><small>{m.role === "assistant" ? "PERSONAL AI" : "YOU"}</small><p>{m.content}</p></div></div>)}{busy && <div className="chat-message assistant"><span className="message-avatar">✳</span><div><small>PERSONAL AI</small><p className="typing"><i/><i/><i/></p></div></div>}<div ref={bottom}/></div>}</div><form className="chat-composer" onSubmit={e => send(e)}><textarea value={input} onChange={e => setInput(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} placeholder="Tell me what you’re thinking…" rows={2}/><div className="composer-foot"><span>↵ Send&nbsp; · &nbsp;Shift + ↵ for a new line</span><button className="send-button" disabled={busy || !input.trim()} aria-label="Send message">↗</button></div></form>{error && <div className="chat-error" role="alert">{error}</div>}<div className="chat-privacy">✦ &nbsp; Your conversations belong to your personal space.</div></div></div>;
}
