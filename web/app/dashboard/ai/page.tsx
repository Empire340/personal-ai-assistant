"use client";

import { CSSProperties, FormEvent, useEffect, useRef, useState } from "react";
import { api, isAbortError, savedToken, streamChat } from "@/lib/api";
import { takeSharedText } from "@/lib/shareRouting";
import styles from "./page.module.css";
import { VOICE_OPTIONS, customVoiceId, loadCustomVoices, loadSelectedVoice, referenceIdFor, saveSelectedVoice, useLiveVoice, voiceStatusNote } from "@/lib/voices";

type ChatMessage = { id: number; role: "user" | "assistant"; content: string; audioUrl?: string; audioNote?: string; pending?: boolean; failed?: boolean; retryText?: string };
type HistoryMessage = { id?: number; role: string; content: string; created_at?: string };
type VoiceResponse = { reply?: string | null; audio_base64?: string | null; format?: string | null; formats?: { mp3?: string; ogg?: string; m4a?: string } | null; audio_error?: string | null };
const ideas = ["Help me think through a big decision", "Write this in my voice", "What should I focus on today?"];

function PaperPlaneIcon() {
  return <svg className="premium-send-icon" viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false"><path d="M21.5 2.5 10.8 13.2" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round"/><path d="M21.5 2.5 14.7 21.5l-3.9-8.3-8.3-3.9 19-6.8Z" stroke="currentColor" strokeWidth="2.1" strokeLinejoin="round"/></svg>;
}
function WaveIcon() {
  return <svg className="premium-voice-icon" viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false"><path d="M4 10v4M8 7v10M12 4v16M16 7v10M20 10v4" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round"/></svg>;
}
function MicIcon() {
  return <svg className="premium-voice-icon" viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false"><rect x="9" y="3" width="6" height="11" rx="3" stroke="currentColor" strokeWidth="2"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/></svg>;
}
/** Musk AI red orb: scale/glow/waves follow the real audio level
 *  (mic in, playback out); CSS fallback pulse covers analysers that
 *  are unavailable (e.g. SpeechRecognition-only browsers). */
function VoiceOrb({ level, active, speaking }: { level: number; active: boolean; speaking: boolean }) {
  const style = { "--voice-level": Math.max(0, Math.min(1, level)).toFixed(3) } as CSSProperties;
  return <div className={`premium-voice-orb${active ? " active" : ""}${speaking ? " speaking" : ""}`} style={style} aria-hidden="true">
    <span className="premium-voice-wave wave-one"/><span className="premium-voice-wave wave-two"/><span className="premium-voice-wave wave-three"/>
    <span className="premium-voice-orb-core"><img src="/musk-ai-orb.webp" alt=""/></span>
  </div>;
}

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
  const [historyState, setHistoryState] = useState(""); const [historyOpen, setHistoryOpen] = useState(false); const [studioOpen, setStudioOpen] = useState(false); const [sidebarOpen,setSidebarOpen]=useState(false); const [sideSearch,setSideSearch]=useState(""); const [plusOpen,setPlusOpen]=useState(false);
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
  const speaking = live.speaking;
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
    setSidebarOpen(true); setHistoryOpen(true); setHistoryState("Loading your history…");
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

  function startLiveFromDock() {
    setVoiceNote(""); setError("");
    if (!voiceOn) {
      setVoiceOn(true);
      localStorage.setItem("pa_chat_voice_enabled", "1");
      window.dispatchEvent(new Event("pa-voice-change"));
    }
    live.startLive();
  }
  function toggleDictation() {
    if (live.dictating) { live.stopDictation(); return; }
    setVoiceNote(""); setError("");
    live.startDictation();
  }

  const voiceActive = speaking || live.live || live.dictating || live.transcribing;
  const voiceStatus = speaking ? "Speaking — talk or tap Interrupt to cut in"
    : live.transcribing ? "Transcribing…"
    : busy && live.live ? "Thinking…"
    : live.live ? "Live — listening, pause to send"
    : live.dictating ? "Dictating — tap Stop & send when finished"
    : voiceOn ? "Voice replies on" : "Voice replies off";
  const sideChats=[...history].reverse().filter(m=>m.role==="user"&&m.content.toLowerCase().includes(sideSearch.toLowerCase()));
  // Plain full-screen chat, like Muse: no cards anywhere. Messages flow
  // on the page itself, composer pinned at the bottom, history in sidebar.
  return <div ref={rootRef} className={`chat-page muse-chat plain-chat ${styles.root}`}>
  <div className="plain-chat-top">
    <button type="button" className="muse-hamburger" aria-label="Open menu" aria-expanded={sidebarOpen} onClick={()=>{setSidebarOpen(true); void loadHistory();}}>☰</button>
    <span className="plain-chat-title"><span aria-hidden="true">🤖</span> Musk AI</span>
  </div>
  {sidebarOpen&&<><button type="button" className="muse-scrim" aria-label="Close menu" onClick={()=>setSidebarOpen(false)}/>
  <aside className="muse-sidebar" aria-label="Chat menu">
    <div className="muse-side-brand"><span aria-hidden="true">🤖</span><b>Musk AI</b><button type="button" aria-label="Close menu" onClick={()=>setSidebarOpen(false)}>×</button></div>
    <div className="muse-side-search muse-side-search-top premium-side-new"><button type="button" aria-label="New chat" title="New chat" onClick={()=>{setMessages([]);setInput("");setSidebarOpen(false);requestAnimationFrame(()=>inputRef.current?.focus());}}>✎ New chat</button></div><div className="muse-side-scroll">
      <div className="muse-side-label">TABS</div>
      <nav className="muse-side-nav">
        <a className="active" href="/dashboard/ai">🤖 Main chat</a>
      </nav>
      <div className="premium-history-dropdown">
        <button type="button" className="premium-history-button" aria-expanded={historyOpen} aria-controls="ai-history-panel" onClick={()=>{const next=!historyOpen; setHistoryOpen(next); if(next) void loadHistory();}}>
          <span>History</span><span className="premium-history-pill">{historyOpen ? "Close" : "Open"}</span>
        </button>
        {historyOpen && <div className="premium-history-panel" id="ai-history-panel">
          <input value={sideSearch} onChange={e=>setSideSearch(e.target.value)} placeholder="Search history" aria-label="Search history"/>
          {historyState?<p className="muse-side-note">{historyState}</p>:!sideChats.length?<p className="muse-side-note">No past chats yet.</p>:
          <div className="muse-side-chats">{sideChats.map((m,i)=><div key={m.id??i} className="muse-side-chat"><button type="button" onClick={()=>{setInput(m.content);setSidebarOpen(false);requestAnimationFrame(()=>inputRef.current?.focus());}}><span className={styles.historyTitle}>{m.content}</span><span className={styles.openPill}>Open</span></button>{m.id!=null&&<button type="button" aria-label="Delete history" onClick={()=>void deleteHistoryEntry(m.id)}>×</button>}</div>)}</div>}
          {history.length>0&&<button type="button" className="muse-clear" onClick={()=>void clearHistory()}>Delete all history</button>}
        </div>}
      </div>
      <div className="muse-side-label">MORE</div>
      <nav className="muse-side-nav">
        <a href="/dashboard">🏠 Home</a>
      </nav>
      <div className="premium-studio-dropdown">
        <button type="button" className="premium-studio-button" aria-expanded={studioOpen} aria-controls="ai-studio-panel" onClick={()=>setStudioOpen(!studioOpen)}>
          <span>🎙 Studio</span><span className="premium-studio-pill">{studioOpen ? "Close" : "Open"}</span>
        </button>
        {studioOpen && <div className="premium-studio-panel" id="ai-studio-panel">
          <a href="/dashboard/studio/voice"><span>🎙 Voice Studio</span><span className={styles.openPill}>Open</span></a>
          <a href="/dashboard/studio/reply"><span>💬 Smart Reply</span><span className={styles.openPill}>Open</span></a>
          <a href="/dashboard/studio/image"><span>▧ Image Studio</span><span className={styles.openPill}>Open</span></a>
        </div>}
      </div>
    </div>
    <div className="muse-settings-bar"><a href="/dashboard/settings">⚙ Settings</a><a href="/dashboard/settings#voices">🎙 Voices</a><a href="/dashboard/settings#profile">👤 Profile</a></div>
  </aside></>}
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
  <section className={`premium-voice-dock${voiceActive ? " active" : ""}`} aria-label="Voice controls">
    <VoiceOrb level={live.audioLevel} active={voiceActive} speaking={speaking}/>
    <div className="premium-voice-copy">
      <b>{voiceStatus}</b>
      {(live.heard || live.interim)
        ? <span className="voice-live-transcript" aria-live="polite">{live.heard}{live.interim && <em>{live.heard ? " " : ""}{live.interim}</em>}</span>
        : <small>{voiceStatusNote(voiceId)} <a href="/dashboard/settings#voices">Voices</a></small>}
      {(voiceNote || live.micError || live.micNote) && <small role="status">{voiceNote || live.micError || live.micNote}</small>}
    </div>
    <div className="premium-voice-actions">
      <button type="button" className={`premium-voice-switch${voiceOn ? " on" : ""}`} role="switch" aria-checked={voiceOn} aria-label="Spoken voice replies" onClick={toggleVoice}>
        <span className="premium-voice-switch-track"><span className="premium-voice-switch-thumb"><img src="/musk-ai-orb.webp" alt=""/></span></span>
        <span>Voice {voiceOn ? "On" : "Off"}</span>
      </button>
      {!live.dictating && (live.live
        ? <button type="button" className="premium-voice-action live-on" aria-pressed={true} aria-label="End live voice" onClick={() => live.stopLive()}><WaveIcon/>End live</button>
        : <button type="button" className="premium-voice-action" aria-pressed={false} aria-label="Start live voice" onClick={startLiveFromDock}><WaveIcon/>Live</button>)}
      {!live.live && <button type="button" className={`premium-voice-action${live.dictating ? " live-on" : ""}`} aria-pressed={live.dictating} aria-label={live.dictating ? "Stop dictation and send" : "Dictate a message"} onClick={toggleDictation}><MicIcon/>{live.dictating ? "Stop & send" : "Dictate"}</button>}
      {speaking && <button type="button" className="premium-voice-action interrupt" aria-label="Interrupt the voice reply" onClick={() => live.stopSpeaking()}>Interrupt</button>}
    </div>
  </section>
  <form ref={composerRef} className="chat-composer muse-composer plain-composer" onSubmit={e => send(e)}>
    <div className="muse-plus-wrap"><button type="button" className="muse-plus" aria-label="Add" aria-expanded={plusOpen} onClick={()=>setPlusOpen(o=>!o)}>+</button>{plusOpen&&<div className="muse-plus-menu"><a href="/dashboard/studio/voice">🎙 Voice note<span className={styles.openPill}>Open</span></a><a href="/dashboard/studio/reply">💬 Smart Reply<span className={styles.openPill}>Open</span></a><a href="/dashboard/studio/image">🖼 Image Studio<span className={styles.openPill}>Open</span></a></div>}</div>
    <textarea ref={inputRef} value={input} onChange={e => setInput(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} placeholder={voiceOn ? (live.live ? "Live voice is listening — or type here…" : live.dictating ? "Dictating… tap Stop & send when finished" : "Talk with Live or Dictate, or type here…") : "Message Musk AI…"} rows={1}/>
    {busy ? <button type="button" className="send-button plain-send premium-send" onClick={stopRequest} aria-label="Stop generating"><svg className="premium-send-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><rect x="6" y="6" width="12" height="12" rx="2.5" fill="currentColor"/></svg></button> : <button className="send-button plain-send premium-send" disabled={!input.trim()} aria-label="Send message"><PaperPlaneIcon/></button>}
  </form>
  </div>;
}
