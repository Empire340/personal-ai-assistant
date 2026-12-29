"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { api, isAbortError, savedToken, streamChat } from "@/lib/api";
import { VOICE_OPTIONS, customVoiceId, loadCustomVoices, loadSelectedVoice, referenceIdFor, saveSelectedVoice, useLiveVoice, voiceStatusNote } from "@/lib/voices";

type ChatMessage = { id: number; role: "user" | "assistant"; content: string; audioUrl?: string; audioNote?: string; pending?: boolean; failed?: boolean; retryText?: string };
type HistoryMessage = { id?: number; role: string; content: string; created_at?: string };
type VoiceResponse = { reply?: string | null; audio_base64?: string | null; format?: string | null; formats?: { mp3?: string; ogg?: string; m4a?: string } | null; audio_error?: string | null };
const ideas = ["Help me think through a big decision", "Write this in my voice", "What should I focus on today?"];

function cleanReply(value: string) {
  return value.replace(/\[[^\]]*\]/g, " ").replace(/\s+([,.;!?])/g, "$1").replace(/\s+/g, " ").trim();
}
function makeAudioUrl(value: string, format?: string | null) {
  const match = value.match(/^data:([^;,]+)?;base64,([\s\S]*)$/);
  const raw = match ? match[2] : value;
  const mimeByFormat: Record<string, string> = { mp3: "audio/mpeg", ogg: "audio/ogg", opus: "audio/ogg; codecs=opus", wav: "audio/wav", m4a: "audio/mp4" };
  const mime = match?.[1] || mimeByFormat[(format || "mp3").toLowerCase()] || "audio/mpeg";
  const bytes = Uint8Array.from(atob(raw), character => character.charCodeAt(0));
  return URL.createObjectURL(new Blob([bytes], { type: mime }));
}

export default function AIPage() {
  const [messages, setMessages] = useState<ChatMessage[]>([]); const [input, setInput] = useState(""); const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  const [voiceOn, setVoiceOn] = useState(false); const [voiceId, setVoiceId] = useState("aria");
  const [voiceNote, setVoiceNote] = useState("");
  const [voiceMenuOpen, setVoiceMenuOpen] = useState(false);
  const [customVoices, setCustomVoices] = useState<{ referenceId: string; name: string }[]>([]);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [history, setHistory] = useState<HistoryMessage[]>([]);
  const [historyState, setHistoryState] = useState(""); const [sidebarOpen,setSidebarOpen]=useState(false); const [sideSearch,setSideSearch]=useState(""); const [plusOpen,setPlusOpen]=useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const urls = useRef<string[]>([]);
  const busyRef = useRef(false); const queuedRef = useRef("");
  // Live voice: continuous listening, pause-to-send, auto-play reply,
  // talk-over/tap barge-in. Dictation updates the composer as you talk.
  const live = useLiveVoice({
    onSend: text => { void send(undefined, text); },
    onDictation: text => setInput(text),
  });
  const listening = live.listening; const speaking = live.speaking;
  const nextId = useRef(1); const request = useRef<AbortController | null>(null);
  const frame = useRef<number | null>(null);
  useEffect(() => {
    const prompt = localStorage.getItem("pa_prompt"); if (prompt) { setInput(prompt); localStorage.removeItem("pa_prompt"); }
    const voiceParam = new URLSearchParams(window.location.search).get("voice");
    if (voiceParam === "1") localStorage.setItem("pa_chat_voice_enabled", "1");
    setVoiceOn(localStorage.getItem("pa_chat_voice_enabled") === "1");
    setVoiceId(loadSelectedVoice());
    setCustomVoices(loadCustomVoices());
    if (new URLSearchParams(window.location.search).get("history") === "1") void openHistory();
    const voiceSync = () => { setVoiceOn(localStorage.getItem("pa_chat_voice_enabled") === "1"); setVoiceId(loadSelectedVoice()); setCustomVoices(loadCustomVoices()); };
    const focusComposer = () => requestAnimationFrame(() => inputRef.current?.focus());
    window.addEventListener("pa-voice-change", voiceSync);
    window.addEventListener("pa-focus-composer", focusComposer);
    return () => { window.removeEventListener("pa-voice-change", voiceSync); window.removeEventListener("pa-focus-composer", focusComposer); request.current?.abort(); if (frame.current) cancelAnimationFrame(frame.current); urls.current.forEach(URL.revokeObjectURL); };
  }, []);
  // Instant while a reply streams in (smooth-scrolling per token judders);
  // smooth for the settled thread.
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: busy ? "auto" : "smooth", block: "end" }); }, [messages, busy]);

  function patchMessage(id: number, patch: Partial<ChatMessage>) {
    setMessages(prev => prev.map(item => item.id === id ? { ...item, ...patch } : item));
  }
  function stopRequest() { request.current?.abort(); }

  function toggleVoice() {
    const next = !voiceOn; setVoiceOn(next); setVoiceNote("");
    localStorage.setItem("pa_chat_voice_enabled", next ? "1" : "0");
    window.dispatchEvent(new Event("pa-voice-change"));
    if (!next) { live.stopLive(); }
  }
  function chooseVoice(id: string) { setVoiceId(id); saveSelectedVoice(id); window.dispatchEvent(new Event("pa-voice-change")); }
  // Musk flow: pick a voice -> dropdown closes -> keyboard opens.
  function pickVoiceFromDropdown(id: string) {
    chooseVoice(id); setVoiceMenuOpen(false);
    requestAnimationFrame(() => inputRef.current?.focus());
  }
  const voiceName = VOICE_OPTIONS.find(v => v.id === voiceId)?.name
    || customVoices.find(v => customVoiceId(v.referenceId) === voiceId)?.name || "Voice";
  async function loadHistory(){const token=savedToken(); if(!token){setHistoryState("Sign in again.");return;} try{const r=await api<{messages:HistoryMessage[]}>("/conversations?limit=1000",{},token); setHistory(r.messages||[]); setHistoryState("");}catch(e){setHistoryState(e instanceof Error?e.message:"Could not load history.");}}
  async function openHistory() {
    setHistoryOpen(true); setHistoryState("Loading your history…");
    const token = savedToken(); if (!token) { setHistoryState("Sign in again to see your history."); return; }
    try {
      const r = await api<{ messages: HistoryMessage[] }>("/conversations?limit=1000", {}, token);
      setHistory(r.messages || []); setHistoryState("");
    } catch (e) { setHistoryState(e instanceof Error ? e.message : "Could not load history."); }
  }
  async function deleteHistoryEntry(id?: number) {
    if (!id || !window.confirm("Delete this from your history? Only you can delete it, and this cannot be undone.")) return;
    const token = savedToken(); if (!token) return;
    try { await api(`/conversations/${id}`, { method: "DELETE" }, token); setHistory(prev => prev.filter(m => m.id !== id)); }
    catch (e) { setHistoryState(e instanceof Error ? e.message : "Delete failed."); }
  }
  async function clearHistory() {
    if (!window.confirm("Delete ALL your past conversations? Only you can do this, and it cannot be undone.")) return;
    const token = savedToken(); if (!token) return;
    try { await api("/conversations", { method: "DELETE" }, token); setHistory([]); }
    catch (e) { setHistoryState(e instanceof Error ? e.message : "Delete failed."); }
  }

  function playAudio(url: string, spokenText = "") { live.playReply(url, spokenText); }
  function stopAudio() { live.stopSpeaking(); }

  async function send(event?: FormEvent, text = input) {
    event?.preventDefault(); const message = text.trim(); if (!message) return;
    if (busyRef.current) { queuedRef.current = message; return; } // talked over thinking: send next
    const token = savedToken(); if (!token) { setError("You’re not signed in. Sign in again to chat."); return; }
    // Optimistic: the question and an empty reply bubble appear instantly;
    // streamed deltas fill the bubble in place.
    const userId = nextId.current++; const replyId = nextId.current++;
    setInput(""); setError("");
    setMessages(prev => [...prev,
      { id: userId, role: "user", content: message },
      { id: replyId, role: "assistant", content: "", pending: true, retryText: message }]);
    busyRef.current = true; setBusy(true);
    const controller = new AbortController(); request.current = controller;
    let raw = "";
    const flush = () => { frame.current = null; patchMessage(replyId, { content: cleanReply(raw) }); };
    try {
      if (voiceOn) {
        const referenceId = referenceIdFor(voiceId);
        const result = await api<VoiceResponse>("/voice-chat", { method: "POST", body: JSON.stringify({ text: message, ...(referenceId ? { reference_id: referenceId } : {}) }), signal: controller.signal, timeoutMs: 90_000 }, token);
        const reply = cleanReply(typeof result.reply === "string" && result.reply.trim() ? result.reply : "Your AI returned an empty text reply.");
        const encoded = result.audio_base64?.trim() || result.formats?.mp3 || result.formats?.ogg || result.formats?.m4a || "";
        const format = result.format || (result.formats?.mp3 ? "mp3" : result.formats?.ogg ? "ogg" : result.formats?.m4a ? "m4a" : "mp3");
        let audioUrl: string | undefined; let audioNote: string | undefined;
        if (encoded) { try { audioUrl = makeAudioUrl(encoded, format); urls.current.push(audioUrl); } catch { audioNote = "Voice audio could not be decoded here. The text reply is still available."; } }
        else audioNote = result.audio_error || "Voice audio was not returned for this reply; text reply only.";
        patchMessage(replyId, { content: reply, audioUrl, audioNote, pending: false });
        if (audioUrl) playAudio(audioUrl, reply); // auto-play immediately
      } else {
        const result = await streamChat(message, token, {
          signal: controller.signal,
          // Batch token updates to one render per animation frame.
          onDelta: (_delta, accumulated) => { raw = accumulated; if (!frame.current) frame.current = requestAnimationFrame(flush); },
        });
        if (frame.current) { cancelAnimationFrame(frame.current); frame.current = null; }
        patchMessage(replyId, { content: cleanReply(result.reply || raw) || "Your AI returned an empty reply.", pending: false });
      }
    }
    catch (e) {
      if (frame.current) { cancelAnimationFrame(frame.current); frame.current = null; }
      if (isAbortError(e)) {
        // User pressed Stop: keep whatever arrived, no error banner.
        patchMessage(replyId, { content: cleanReply(raw), pending: false, audioNote: raw ? "Stopped — partial reply." : undefined, failed: !raw });
        if (!raw) setMessages(prev => prev.filter(item => item.id !== replyId));
      } else {
        patchMessage(replyId, { content: cleanReply(raw) || "That reply didn't come through. Tap Retry and I'll answer again.", pending: false, failed: true });
        setError(e instanceof Error ? e.message : "Your message could not be sent.");
      }
    }
    finally {
      if (request.current === controller) request.current = null;
      busyRef.current = false; setBusy(false);
      const queued = queuedRef.current; queuedRef.current = "";
      if (queued) void send(undefined, queued);
    }
  }

  function retry(message: ChatMessage) {
    if (busy || !message.retryText) return;
    setMessages(prev => prev.filter(item => item.id !== message.id && item.id !== message.id - 1));
    void send(undefined, message.retryText);
  }

  function toggleMic() {
    // Composer mic = one-shot dictation (tap, talk, tap to send).
    // Continuous live conversation lives in the voice panel above.
    if (live.live) { if (speaking) live.stopSpeaking(); return; }
    if (live.dictating) { live.stopDictation(); return; }
    setVoiceNote(""); setError("");
    live.startDictation();
  }

  const sideChats=[...history].reverse().filter(m=>m.role==="user"&&m.content.toLowerCase().includes(sideSearch.toLowerCase()));
  return <div className="chat-page muse-chat">
  <button type="button" className="muse-hamburger" aria-label="Open menu" aria-expanded={sidebarOpen} onClick={()=>{setSidebarOpen(true); void loadHistory();}}>☰</button>
  {sidebarOpen&&<><button type="button" className="muse-scrim" aria-label="Close menu" onClick={()=>setSidebarOpen(false)}/>
  <aside className="muse-sidebar" aria-label="Chat menu">
    <div className="muse-side-brand"><img src="/musk-ai-orb.webp" alt=""/><b>Musk AI</b><button type="button" aria-label="Close menu" onClick={()=>setSidebarOpen(false)}>×</button></div>
    <div className="muse-side-scroll">
      <div className="muse-side-label">TABS</div>
      <nav className="muse-side-nav">
        <a className="active" href="/dashboard/ai">💬 Main chat</a>
        <span className="muse-soon">📰 Feed <small>Coming Soon</small></span>
        <span className="muse-soon">💡 Ideas <small>Coming Soon</small></span>
        <span className="muse-soon">☑ Goals <small>Coming Soon</small></span>
      </nav>
      <div className="muse-side-label">MORE</div>
      <nav className="muse-side-nav">
        <a href="/dashboard/studio">▦ Library</a>
        <a href="/dashboard/settings">🔌 Connectors</a>
        <a href="/dashboard">🤖 Personal AI Assistant</a>
        <a href="/preview">⊞ Create a space</a>
        <a href="/dashboard/studio/voice">🎙 Voice Studio</a>
        <a href="/dashboard/settings">⚙ Settings</a>
      </nav>
      <div className="muse-side-label">SIDE CHATS · HISTORY</div>
      {historyState?<p className="muse-side-note">{historyState}</p>:!sideChats.length?<p className="muse-side-note">No past chats yet.</p>:
      <div className="muse-side-chats">{sideChats.map((m,i)=><div key={m.id??i} className="muse-side-chat"><button type="button" onClick={()=>{setInput(m.content);setSidebarOpen(false);requestAnimationFrame(()=>inputRef.current?.focus());}}>{m.content}</button>{m.id!=null&&<button type="button" aria-label="Delete history" onClick={()=>void deleteHistoryEntry(m.id)}>×</button>}</div>)}</div>}
      {history.length>0&&<button type="button" className="muse-clear" onClick={()=>void clearHistory()}>Delete all history</button>}
    </div>
    <div className="muse-side-search"><input value={sideSearch} onChange={e=>setSideSearch(e.target.value)} placeholder="Search" aria-label="Search history"/><a href="/dashboard/ai" aria-label="New chat">✎</a></div>
  </aside></>}
  <div className="chat-heading"><div><div className="eyebrow">A THOUGHT PARTNER THAT GETS TO KNOW YOU</div><h1>Let’s <em>think.</em></h1><p>Start anywhere. We can figure out the shape of it together.</p></div><div className="chat-heading-controls"><div className="chat-status"><span className="status-dot"/> PERSONAL AI</div><div className="chat-voice-history-row"><div className="voice-dropdown"><button type="button" className="voice-dropdown-button" aria-haspopup="listbox" aria-expanded={voiceMenuOpen} onClick={() => { setCustomVoices(loadCustomVoices()); setVoiceMenuOpen(o => !o); }}>🎙 {voiceName} <span aria-hidden="true">⌄</span></button>{voiceMenuOpen && <div className="voice-dropdown-menu" role="listbox" aria-label="Pick a voice">{VOICE_OPTIONS.map(v => <button key={v.id} type="button" role="option" aria-selected={voiceId === v.id} className={voiceId === v.id ? "selected" : ""} onClick={() => pickVoiceFromDropdown(v.id)}><b>{v.name}</b><small>{v.gender} · {v.description}</small></button>)}{customVoices.map(v => { const id = customVoiceId(v.referenceId); return <button key={id} type="button" role="option" aria-selected={voiceId === id} className={voiceId === id ? "selected" : ""} onClick={() => pickVoiceFromDropdown(id)}><b>{v.name}</b><small>Saved voice</small></button>; })}</div>}</div><button type="button" className="history-button" aria-expanded={historyOpen} onClick={() => historyOpen ? setHistoryOpen(false) : void openHistory()}>◷ History</button></div><button type="button" className={`chat-voice-toggle ${voiceOn ? "on" : ""}`} role="switch" aria-checked={voiceOn} onClick={toggleVoice}><span className="chat-voice-toggle-track"><i/></span> Voice Chat {voiceOn ? "on" : "off"}</button></div></div>
    {voiceOn && <section className="chat-voice-panel"><div className="chat-voice-panel-head"><b>Voice Chat is on</b><small>Start live voice and just talk — pause to send, replies play automatically, talk over a reply or tap Interrupt to cut in. Or dictate with the composer mic, or type.</small></div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", margin: "10px 0" }}>
        {!live.live
          ? <button type="button" className="studio-action-button" onClick={() => { setVoiceNote(""); live.startLive(); }}>▶ Start live voice</button>
          : <button type="button" className="studio-action-button" onClick={() => live.stopLive()}>■ End live voice</button>}
        {speaking && <button type="button" className="studio-action-button" onClick={() => live.stopSpeaking()}>✋ Interrupt</button>}
        <small>{speaking ? "Speaking — talk or tap Interrupt to cut in" : busy ? "Thinking…" : live.live ? "● Live — listening" : live.dictating ? "● Dictating — tap the mic to send" : "Live voice off"}</small>
      </div>
      {(live.heard || live.interim) && <div className="voice-live-transcript" aria-live="polite"><span>{live.heard}</span>{live.interim && <em>{live.heard ? " " : ""}{live.interim}</em>}</div>}
      <p className="voice-picker-note" role="status">{voiceStatusNote(voiceId)}</p>
      <p className="voice-picker-note">Voices live in <a href="/dashboard/settings#voices">Settings → Voices</a> — pick, search, clone and reference IDs there.</p>
      {(voiceNote || live.micError || live.micNote) && <p className="voice-picker-note" role="status">{voiceNote || live.micError || live.micNote}</p>}
      <p className="voice-picker-note">Live voice works best in Chrome or Edge (Firefox has no speech recognition; Safari varies). On speakers the mic can hear the reply itself — headphones prevent that echo.</p>
    </section>}
    {historyOpen && <section className="chat-history-panel" aria-label="History"><div className="chat-history-head"><div><b>History</b><small>Every past conversation is saved here permanently — until you delete it yourself.</small></div><div>{history.length > 0 && <button type="button" className="studio-action-button subtle" onClick={() => void clearHistory()}>Delete all</button>}<button type="button" className="studio-action-button" onClick={() => setHistoryOpen(false)}>Close</button></div></div>{historyState ? <p className="voice-picker-note" role="status">{historyState}</p> : !history.length ? <p className="voice-picker-note">No past conversations yet.</p> : <div className="chat-history-list">{[...history].reverse().map((m, i) => <article key={m.id ?? i}><div><b>{m.role === "assistant" ? "Personal AI" : "You"}</b>{m.created_at && <time>{new Date(m.created_at).toLocaleString()}</time>}<p>{m.content}</p></div>{m.id != null && <button type="button" aria-label="Delete this history entry" onClick={() => void deleteHistoryEntry(m.id)}>Delete</button>}</article>)}</div>}</section>}
    <div className="chat-workspace"><div className="chat-thread">{messages.length === 0 ? <div className="chat-welcome center-avatar-stage"><div className="welcome-orb center-avatar" aria-hidden="true"><img src="/musk-ai-orb.webp" alt=""/></div><h2>What’s on your mind?</h2><p>Bring the big question, the small detail, or the thought you haven’t quite found words for yet.</p><div className="suggestions">{ideas.map((idea, i) => <button key={idea} onClick={() => send(undefined, idea)}><span>0{i + 1}</span>{idea}<b>↗</b></button>)}</div></div> : <><div className="chat-started-avatar" aria-hidden="true"><img src="/musk-ai-orb.webp" alt=""/></div><div className="message-list">{messages.map(m => <div className={`chat-message ${m.role}`} key={m.id}><span className="message-avatar">{m.role === "assistant" ? <img src="/musk-ai-orb.webp" alt=""/> : "YOU"}</span><div><small>{m.role === "assistant" ? "PERSONAL AI" : "YOU"}</small>{m.pending && !m.content ? <p className="typing" aria-label="Your AI is thinking"><i/><i/><i/></p> : m.content ? <p>{m.content}{m.pending ? " ▍" : ""}</p> : null}{m.role === "assistant" && (m.audioUrl || m.audioNote || m.failed) && <div className="voice-turn-controls">{m.audioUrl && <><button type="button" onClick={() => playAudio(m.audioUrl!, m.content)}>▶ Replay voice</button>{speaking && <button type="button" onClick={stopAudio}>■ Stop audio</button>}</>}{m.failed && !busy && <button type="button" onClick={() => retry(m)}>↻ Retry</button>}{m.audioNote && <small className="voice-audio-note">{m.audioNote}</small>}</div>}</div></div>)}<div ref={bottom}/></div></>}</div>
    <form className="chat-composer muse-composer" onSubmit={e => send(e)}><div className="muse-plus-wrap"><button type="button" className="muse-plus" aria-label="Add" aria-expanded={plusOpen} onClick={()=>setPlusOpen(o=>!o)}>+</button>{plusOpen&&<div className="muse-plus-menu"><a href="/dashboard/studio/voice">🎙 Voice note</a><a href="/dashboard/studio/reply">↗ Reply Studio</a><span>📎 Attach <small>Coming Soon</small></span><span>🖼 Image <small>Coming Soon</small></span></div>}</div><textarea ref={inputRef} value={input} onChange={e => setInput(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} placeholder={voiceOn ? (live.live ? "Live voice is listening — or type here…" : live.dictating ? "Dictating… tap the mic to stop and send" : "Talk with the mic, or type here…") : "Tell me what you’re thinking…"} rows={2}/><div className="composer-foot"><span>{voiceOn ? (speaking ? "Your AI is speaking — talk or tap ✋ to interrupt" : live.live ? "● Live — pause to send" : live.dictating ? "● Dictating — tap mic to send" : "Voice Chat on · replies are spoken") : busy ? "Writing… tap ■ to stop" : "↵ Send · Shift + ↵ for a new line"}</span><div className="composer-actions">{<button type="button" className={`chat-mic-button muse-mic ${listening ? "listening" : ""}`} onClick={toggleMic} aria-label={live.live ? (speaking ? "Interrupt the voice reply" : "Live voice is listening") : live.dictating ? "Stop dictation and send" : "Dictate a message"}>{listening ? "■" : "🎙"}</button>}{busy ? <button type="button" className="send-button" onClick={stopRequest} aria-label="Stop generating">■</button> : <button className="send-button" disabled={!input.trim()} aria-label="Send message">↗</button>}</div></div></form>
    {error && <div className="chat-error" role="alert">{error}</div>}<div className="chat-privacy">✦ &nbsp; Your conversations are saved in History permanently, until you delete them yourself.</div></div></div>;
}
