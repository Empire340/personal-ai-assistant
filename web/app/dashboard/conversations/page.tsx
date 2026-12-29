"use client";

import { useEffect, useState } from "react";
import { api, Message, savedToken } from "@/lib/api";

export default function ConversationsPage() {
  const [messages, setMessages] = useState<Message[]>([]); const [loading, setLoading] = useState(true); const [error, setError] = useState("");
  useEffect(() => { const token = savedToken(); if (!token) return; api<{ messages: Message[] }>("/conversations", {}, token).then(r => setMessages(r.messages || [])).catch(e => setError(e.message)).finally(() => setLoading(false)); }, []);
  return <><div className="page-heading"><div><div className="eyebrow">A TRAIL OF THOUGHTS</div><h1>Your <em>conversations.</em></h1><p>Return to a thought, or start a fresh one with your AI.</p></div><a className="button button-gold" href="/dashboard/ai">New conversation ↗</a></div><section className="panel conversation-panel"><div className="panel-heading"><div><div className="eyebrow">YOUR RECENT HISTORY</div><h2>Conversations</h2></div><span className="count-badge">{messages.length} messages</span></div>{loading ? <div className="inline-empty"><span className="loader"/> Loading your conversations…</div> : error ? <div className="inline-empty">Couldn’t load conversations. {error}</div> : !messages.length ? <div className="empty-state"><span>◷</span><b>A fresh page, for now.</b><p>Your conversations will show up here when you begin.</p><a href="/dashboard/ai">Start your first conversation ↗</a></div> : <div className="conversation-list">{messages.map((m, i) => <article key={`${m.created_at || ""}-${i}`} className="conversation-item"><span className={`conversation-avatar ${m.role === "assistant" ? "assistant-avatar" : ""}`}>{m.role === "assistant" ? "✳" : "YOU"}</span><div><div className="conversation-meta"><b>{m.role === "assistant" ? "Personal AI" : "You"}</b><time>{m.created_at ? new Date(m.created_at).toLocaleString() : ""}</time></div><p>{m.content}</p></div></article>)}</div>}</section></>;
}
