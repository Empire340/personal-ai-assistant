"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { api, isAbortError, savedToken, streamChat } from "@/lib/api";
import { takeSharedText } from "@/lib/shareRouting";
import styles from "./page.module.css";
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
  const [history, setHistory] = useState<HistoryMessage[]>([]);
  const [historyState, setHistoryState] = useState(""); const [sidebarOpen,setSidebarOpen]=useState(false); const [sideSearch,setSideSearch]=useState(""); const [plusOpen,setPlusOpen]=useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const composerRef = useRef<HTMLFormElement>(null);
  // Text shared into Musk AI and routed to Chat: prefill the composer
  // exactly as shared; Musk reviews and sends it himself.
  useEffect(() => { const shared = takeSharedText("chat"); if (shared) { setInput(shared); requestAnimationFrame(() => inputRef.current?.focus()); } }, []);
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

  // Composer stays centred and sits close above the keyboard: on
  // visualViewport resize/scroll (keyboard opening) it is fixed at
  // keyboard-height + 10px immediately (no transition, direct style),
  // centred on the chat column; when the keyboard closes the inline
  // position is cleared and it returns to its normal sticky place.
  // Handles both overlay keyboards (iOS: visual viewport shrinks) and
  // resizing layouts (Android: layout viewport shrinks from baseline).
  useEffect(() => {
    const vv = window.visualViewport;
    if (!vv) return;
    let raf = 0;
    let baseline = window.innerHeight;
    const update = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        const form = composerRef.current;
        const root = rootRef.current;
        if (!form || !root) return;
        const overlay = Math.max(0, window.innerHeight - vv.height - vv.offsetTop);
        const layoutShrink = Math.max(0, baseline - window.innerHeight);
        if (overlay + layoutShrink > 80) {
          const column = root.getBoundingClientRect();
          // Keep the composer's exact width (so its centre never moves);
          // capture it before fixing, reuse it while the keyboard is up.
          if (!form.classList.contains(styles.composerKeyboard)) {
            form.dataset.composerWidth = String(form.getBoundingClientRect().width);
          }
          const width = Math.min(820, column.width, Number(form.dataset.composerWidth) || column.width);
          form.classList.add(styles.composerKeyboard);
          // !important: globals pins the phone composer with bottom:78px
          // !important, which would otherwise override the keyboard lift.
          form.style.setProperty("left", `${column.left + (column.width - width) / 2}px`, "important");
          form.style.setProperty("width", `${width}px`, "important");
          form.style.setProperty("bottom", `${overlay + 10}px`, "important");
          root.style.setProperty("--composer-space", `${form.offsetHeight + 18}px`);
          root.classList.add(styles.keyboardOpen);
        } else {
          baseline = window.innerHeight;
          form.classList.remove(styles.composerKeyboard);
          form.style.removeProperty("left");
          form.style.removeProperty("width");
          form.style.removeProperty("bottom");
          delete form.dataset.composerWidth;
          root.classList.remove(styles.keyboardOpen);
          root.style.removeProperty("--composer-space");
        }
      });
    };
    update();
    vv.addEventListener("resize", update);
    vv.addEventListener("scroll", update);
    window.addEventListener("resize", update);
    window.addEventListener("orientationchange", update);
    return () => {
      cancelAnimationFrame(raf);
      vv.removeEventListener("resize", update);
      vv.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
      window.removeEventListener("orientationchange", update);
    };
  }, []);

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
    setSidebarOpen(true); setHistoryState("Loading your history…");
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
        const result = await api<VoiceResponse>("/voice-chat", { method: "POST", body: JSON.stringify({ text: message, ...(referenceId ? { reference_id: referenceId } : {}) }), signal: controller.signal, timeoutMs: 150_000 }, token);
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
  // Plain full-screen chat, like Muse: no cards anywhere. Messages flow
  // on the page itself, composer pinned at the bottom, history in sidebar.
  return <div ref={rootRef} className={`chat-page muse-chat plain-chat ${styles.root}`}>
  <div className="plain-chat-top">
    <button type="button" className="muse-hamburger" aria-label="Open menu" aria-expanded={sidebarOpen} onClick={()=>{setSidebarOpen(true); void loadHistory();}}>☰</button>
    <span className="plain-chat-title"><span aria-hidden="true">🤖</span> Musk AI</span>
    <div className="plain-chat-controls">
      <button type="button" className={`chat-voice-toggle plain-control ${voiceOn ? "on" : ""}`} role="switch" aria-checked={voiceOn} onClick={toggleVoice}><span className="chat-voice-toggle-track"><i/></span> Voice {voiceOn ? "on" : "off"}</button>
    </div>
  </div>
  {sidebarOpen&&<><button type="button" className="muse-scrim" aria-label="Close menu" onClick={()=>setSidebarOpen(false)}/>
  <aside className="muse-sidebar" aria-label="Chat menu">
    <div className="muse-side-brand"><span aria-hidden="true">🤖</span><b>Musk AI</b><button type="button" aria-label="Close menu" onClick={()=>setSidebarOpen(false)}>×</button></div>
    <div className="muse-side-search muse-side-search-top"><input value={sideSearch} onChange={e=>setSideSearch(e.target.value)} placeholder="Search" aria-label="Search chats and menu"/><button type="button" aria-label="New chat" title="New chat" onClick={()=>{setMessages([]);setInput("");setSidebarOpen(false);requestAnimationFrame(()=>inputRef.current?.focus());}}>✎</button></div><div className="muse-side-scroll">
      <div className="muse-side-label">TABS</div>
      <nav className="muse-side-nav">
        <a className="active" href="/dashboard/ai">🤖 Main chat</a>
        <span className="muse-soon">📰 Feed <small>Coming Soon</small></span>
        <span className="muse-soon">💡 Ideas <small>Coming Soon</small></span>
        <span className="muse-soon">☑ Goals <small>Coming Soon</small></span>
      </nav>
      <div className="muse-side-label">MORE</div>
      <nav className="muse-side-nav">
        <a href="/dashboard">🏠 Home</a><a href="/dashboard/studio">🎙 Studio</a><a href="/dashboard/studio/reply">💬 Reply Studio</a><a href="/dashboard/settings#memory">✦ Library / Memory</a>
        <a href="/dashboard/settings">🔌 Connectors</a>
        <a href="/dashboard">🤖 Personal AI Assistant</a>
        <a href="/preview">⊞ Create a space</a>
        <a href="/dashboard/studio/voice">🎙 Voice Studio</a>
        <a href="/dashboard/settings">⚙ Settings</a>
      </nav>
      <div className="muse-side-label">SIDE CHATS · HISTORY</div>
      {historyState?<p className="muse-side-note">{historyState}</p>:!sideChats.length?<p className="muse-side-note">No past chats yet.</p>:
      <div className="muse-side-chats">{sideChats.map((m,i)=><div key={m.id??i} className="muse-side-chat"><button type="button" onClick={()=>{setInput(m.content);setSidebarOpen(false);requestAnimationFrame(()=>inputRef.current?.focus());}}><span className={styles.historyTitle}>{m.content}</span><span className={styles.openPill}>Open</span></button>{m.id!=null&&<button type="button" aria-label="Delete history" onClick={()=>void deleteHistoryEntry(m.id)}>×</button>}</div>)}</div>}
      {history.length>0&&<button type="button" className="muse-clear" onClick={()=>void clearHistory()}>Delete all history</button>}
    </div>
    <div className="muse-settings-bar"><a href="/dashboard/settings">⚙ Settings</a><a href="/dashboard/settings#voices">🎙 Voices</a><a href="/dashboard/settings#profile">👤 Profile</a><a href="/dashboard/settings#privacy">🔒 Privacy</a></div>
  </aside></>}
  {voiceOn && <div className="plain-voice-strip">
      {!live.live
        ? <button type="button" className="plain-text-button" onClick={() => { setVoiceNote(""); live.startLive(); }}>▶ Start live voice</button>
        : <button type="button" className="plain-text-button" onClick={() => live.stopLive()}>■ End live voice</button>}
      {speaking && <button type="button" className="plain-text-button" onClick={() => live.stopSpeaking()}>✋ Interrupt</button>}
      <small>{speaking ? "Speaking — talk or tap Interrupt to cut in" : busy ? "Thinking…" : live.live ? "● Live — listening, pause to send" : live.dictating ? "● Dictating — tap the mic to send" : "Voice on — replies are spoken"}</small>
      {(live.heard || live.interim) && <span className="voice-live-transcript" aria-live="polite">{live.heard}{live.interim && <em>{live.heard ? " " : ""}{live.interim}</em>}</span>}
      <small>{voiceStatusNote(voiceId)} Voices: <a href="/dashboard/settings#voices">Settings → Voices</a></small>
      {(voiceNote || live.micError || live.micNote) && <small role="status">{voiceNote || live.micError || live.micNote}</small>}
    </div>}
  <div className="plain-thread">
    {messages.length === 0
      ? <div className="chat-welcome plain-welcome"><h2>What’s on your mind?</h2><div className="plain-suggestions">{ideas.map(idea => <button key={idea} type="button" onClick={() => send(undefined, idea)}>{idea}</button>)}</div></div>
      : <div className="message-list plain-messages">{messages.map(m => <div className={`chat-message plain-message ${m.role}`} key={m.id}>
          {m.pending && !m.content
            ? <p className="typing" aria-label="Your AI is thinking"><i/><i/><i/></p>
            : m.content ? <p>{m.content}{m.pending ? " ▍" : ""}</p> : null}
          {m.role === "assistant" && (m.audioUrl || m.audioNote || m.failed) && <div className="voice-turn-controls">{m.audioUrl && <><button type="button" onClick={() => playAudio(m.audioUrl!, m.content)}>▶ Replay voice</button>{speaking && <button type="button" onClick={stopAudio}>■ Stop audio</button>}</>}{m.failed && !busy && <button type="button" onClick={() => retry(m)}>↻ Retry</button>}{m.audioNote && <small className="voice-audio-note">{m.audioNote}</small>}</div>}
        </div>)}<div ref={bottom}/></div>}
  </div>
  {error && <div className="plain-error" role="alert">{error}</div>}
  <form ref={composerRef} className="chat-composer muse-composer plain-composer" onSubmit={e => send(e)}>
    <div className="muse-plus-wrap"><button type="button" className="muse-plus" aria-label="Add" aria-expanded={plusOpen} onClick={()=>setPlusOpen(o=>!o)}>+</button>{plusOpen&&<div className="muse-plus-menu"><a href="/dashboard/studio/voice">🎙 Voice note<span className={styles.openPill}>Open</span></a><a href="/dashboard/studio/reply">💬 Reply Studio<span className={styles.openPill}>Open</span></a><span>📎 Attach <small>Coming Soon</small></span><span>🖼 Image <small>Coming Soon</small></span></div>}</div>
    <textarea ref={inputRef} value={input} onChange={e => setInput(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} placeholder={voiceOn ? (live.live ? "Live voice is listening — or type here…" : live.dictating ? "Dictating… tap the mic to stop and send" : "Talk with the mic, or type here…") : "Message Musk AI…"} rows={1}/>
    <button type="button" className={`chat-mic-button muse-mic ${listening ? "listening" : ""}`} onClick={toggleMic} aria-label={live.live ? (speaking ? "Interrupt the voice reply" : "Live voice is listening") : live.dictating ? "Stop dictation and send" : "Dictate a message"}>{listening ? "■" : "🎙"}</button>
    {busy ? <button type="button" className="send-button plain-send" onClick={stopRequest} aria-label="Stop generating">■</button> : <button className="send-button plain-send" disabled={!input.trim()} aria-label="Send message">↑</button>}
  </form>
  </div>;
}
