"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { api, savedToken } from "@/lib/api";
import VoicePicker from "@/components/VoicePicker";
import { loadSelectedVoice, referenceIdFor, saveSelectedVoice } from "@/lib/voices";

type ChatMessage = { role: "user" | "assistant"; content: string; audioUrl?: string; audioNote?: string };
type VoiceResponse = { reply?: string | null; audio_base64?: string | null; format?: string | null; formats?: { mp3?: string; ogg?: string; m4a?: string } | null };
type SpeechAlternative = { transcript: string };
type SpeechResult = { isFinal: boolean; length: number; [index: number]: SpeechAlternative };
type SpeechResultList = { length: number; [index: number]: SpeechResult };
type SpeechEvent = Event & { resultIndex: number; results: SpeechResultList };
type SpeechErrorEvent = Event & { error: string };
interface SpeechRecognitionLike {
  continuous: boolean; interimResults: boolean; lang: string;
  onresult: ((event: SpeechEvent) => void) | null;
  onerror: ((event: SpeechErrorEvent) => void) | null;
  onend: (() => void) | null;
  start(): void; stop(): void; abort(): void;
}
interface SpeechRecognitionConstructor { new (): SpeechRecognitionLike }
declare global { interface Window { SpeechRecognition?: SpeechRecognitionConstructor; webkitSpeechRecognition?: SpeechRecognitionConstructor } }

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
  const [listening, setListening] = useState(false); const [speaking, setSpeaking] = useState(false); const [voiceNote, setVoiceNote] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const recognition = useRef<SpeechRecognitionLike | null>(null);
  const finalText = useRef(""); const shouldSend = useRef(false);
  const audioRef = useRef<HTMLAudioElement | null>(null); const urls = useRef<string[]>([]);
  useEffect(() => {
    const prompt = localStorage.getItem("pa_prompt"); if (prompt) { setInput(prompt); localStorage.removeItem("pa_prompt"); }
    setVoiceOn(localStorage.getItem("pa_chat_voice_enabled") === "1");
    setVoiceId(loadSelectedVoice());
    return () => { recognition.current?.abort(); audioRef.current?.pause(); urls.current.forEach(URL.revokeObjectURL); };
  }, []);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, busy]);

  function toggleVoice() {
    const next = !voiceOn; setVoiceOn(next); setVoiceNote("");
    localStorage.setItem("pa_chat_voice_enabled", next ? "1" : "0");
    if (!next) { shouldSend.current = false; recognition.current?.abort(); setListening(false); audioRef.current?.pause(); setSpeaking(false); }
  }
  function chooseVoice(id: string) { setVoiceId(id); saveSelectedVoice(id); }

  function playAudio(url: string) {
    audioRef.current?.pause();
    const player = new Audio(url); audioRef.current = player;
    player.onplay = () => setSpeaking(true);
    player.onended = () => { setSpeaking(false); if (audioRef.current === player) audioRef.current = null; };
    player.onpause = () => setSpeaking(false);
    player.play().catch(() => { setSpeaking(false); setVoiceNote("Voice playback could not start in this browser. The text reply is above."); });
  }
  function stopAudio() { audioRef.current?.pause(); audioRef.current = null; setSpeaking(false); }

  async function send(event?: FormEvent, text = input) {
    event?.preventDefault(); const message = text.trim(); if (!message || busy) return;
    const token = savedToken(); if (!token) { setError("You’re not signed in. Sign in again to chat."); return; }
    setInput(""); setError(""); setMessages(prev => [...prev, { role: "user", content: message }]); setBusy(true);
    try {
      if (voiceOn) {
        const referenceId = referenceIdFor(voiceId);
        const result = await api<VoiceResponse>("/voice-chat", { method: "POST", body: JSON.stringify({ text: message, ...(referenceId ? { reference_id: referenceId } : {}) }) }, token);
        const reply = cleanReply(typeof result.reply === "string" && result.reply.trim() ? result.reply : "Your AI returned an empty text reply.");
        const encoded = result.audio_base64?.trim() || result.formats?.mp3 || result.formats?.ogg || result.formats?.m4a || "";
        const format = result.format || (result.formats?.mp3 ? "mp3" : result.formats?.ogg ? "ogg" : result.formats?.m4a ? "m4a" : "mp3");
        let audioUrl: string | undefined; let audioNote: string | undefined;
        if (encoded) { try { audioUrl = makeAudioUrl(encoded, format); urls.current.push(audioUrl); } catch { audioNote = "Voice audio could not be decoded here. The text reply is still available."; } }
        else audioNote = "Voice audio was not returned for this reply; text reply only.";
        setMessages(prev => [...prev, { role: "assistant", content: reply, audioUrl, audioNote }]);
        if (audioUrl) playAudio(audioUrl);
      } else {
        const result = await api<{ reply: string; provider: string; recalled: { id: string; text: string }[] }>("/chat", { method: "POST", body: JSON.stringify({ message }) }, token);
        setMessages(prev => [...prev, { role: "assistant", content: cleanReply(result.reply || "") }]);
      }
    }
    catch (e) { setError(e instanceof Error ? e.message : "Your message could not be sent."); }
    finally { setBusy(false); }
  }

  function toggleMic() {
    if (listening) { shouldSend.current = true; recognition.current?.stop(); return; }
    if (busy) return;
    const Constructor = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Constructor) { setVoiceNote("Speech recognition is unsupported in this browser. Type your message — replies will still be spoken while Voice Chat is on."); return; }
    setVoiceNote(""); setError(""); finalText.current = ""; shouldSend.current = false;
    const instance = new Constructor(); recognition.current = instance;
    instance.lang = "en-US"; instance.continuous = true; instance.interimResults = true;
    instance.onresult = event => {
      let final = ""; let pending = "";
      for (let index = 0; index < event.results.length; index++) { const item = event.results[index]; if (item.isFinal) final += `${item[0].transcript} `; else pending += `${item[0].transcript} `; }
      finalText.current = final.trim(); setInput((final + pending).trim());
    };
    instance.onerror = event => {
      shouldSend.current = false; setListening(false);
      const messages: Record<string, string> = { "not-allowed": "Microphone permission was denied. Allow microphone access in your browser settings and try again.", "service-not-allowed": "The browser’s speech recognition service is not allowed. Check browser permissions or type instead.", "no-speech": "No speech was heard. Tap the mic and try again.", network: "Speech recognition had a network problem. Check your connection or type instead." };
      setVoiceNote(messages[event.error] || `Speech recognition error (${event.error}). You can still type your message.`);
    };
    instance.onend = () => {
      setListening(false); recognition.current = null;
      if (shouldSend.current) { shouldSend.current = false; if (finalText.current) void send(undefined, finalText.current); else setVoiceNote("No speech was heard. Tap the mic and try again."); }
    };
    try { instance.start(); setListening(true); } catch { setVoiceNote("The microphone could not start. Check browser permissions and try again."); }
  }

  return <div className="chat-page"><div className="chat-heading"><div><div className="eyebrow">A THOUGHT PARTNER THAT GETS TO KNOW YOU</div><h1>Let’s <em>think.</em></h1><p>Start anywhere. We can figure out the shape of it together.</p></div><div className="chat-heading-controls"><div className="chat-status"><span className="status-dot"/> PERSONAL AI</div><button type="button" className={`chat-voice-toggle ${voiceOn ? "on" : ""}`} role="switch" aria-checked={voiceOn} onClick={toggleVoice}><span className="chat-voice-toggle-track"><i/></span> Voice Chat {voiceOn ? "on" : "off"}</button></div></div>
    {voiceOn && <section className="chat-voice-panel"><div className="chat-voice-panel-head"><b>Voice Chat is on</b><small>Tap the mic to talk, or type — your AI replies out loud. Turn it off for normal text chat.</small></div><VoicePicker value={voiceId} onChange={chooseVoice}/>{voiceNote && <p className="voice-picker-note" role="status">{voiceNote}</p>}</section>}
    <div className="chat-workspace"><div className="chat-thread">{messages.length === 0 ? <div className="chat-welcome"><div className="welcome-orb"><img src="/musk-ai-logo.webp" alt=""/></div><h2>What’s on your mind?</h2><p>Bring the big question, the small detail, or the thought you haven’t quite found words for yet.</p><div className="suggestions">{ideas.map((idea, i) => <button key={idea} onClick={() => send(undefined, idea)}><span>0{i + 1}</span>{idea}<b>↗</b></button>)}</div></div> : <div className="message-list">{messages.map((m, i) => <div className={`chat-message ${m.role}`} key={i}><span className="message-avatar">{m.role === "assistant" ? <img src="/musk-ai-logo.webp" alt=""/> : "YOU"}</span><div><small>{m.role === "assistant" ? "PERSONAL AI" : "YOU"}</small><p>{m.content}</p>{m.role === "assistant" && (m.audioUrl || m.audioNote) && <div className="voice-turn-controls">{m.audioUrl && <><button type="button" onClick={() => playAudio(m.audioUrl!)}>▶ Replay voice</button>{speaking && <button type="button" onClick={stopAudio}>■ Stop audio</button>}</>}{m.audioNote && <small className="voice-audio-note">{m.audioNote}</small>}</div>}</div></div>)}{busy && <div className="chat-message assistant"><span className="message-avatar"><img src="/musk-ai-logo.webp" alt=""/></span><div><small>PERSONAL AI</small><p className="typing"><i/><i/><i/></p></div></div>}<div ref={bottom}/></div>}</div>
    <form className="chat-composer" onSubmit={e => send(e)}><textarea value={input} onChange={e => setInput(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} placeholder={voiceOn ? (listening ? "Listening… tap the mic to stop and send" : "Talk with the mic, or type here…") : "Tell me what you’re thinking…"} rows={2}/><div className="composer-foot"><span>{voiceOn ? (listening ? "● Listening — tap mic to send" : speaking ? "Your AI is speaking…" : "Voice Chat on · replies are spoken") : "↵ Send · Shift + ↵ for a new line"}</span><div className="composer-actions">{voiceOn && <button type="button" className={`chat-mic-button ${listening ? "listening" : ""}`} onClick={toggleMic} disabled={busy} aria-label={listening ? "Stop listening and send" : "Talk to your AI"}>{listening ? "■" : "🎙"}</button>}<button className="send-button" disabled={busy || !input.trim()} aria-label="Send message">↗</button></div></div></form>
    {error && <div className="chat-error" role="alert">{error}</div>}<div className="chat-privacy">✦ &nbsp; Your conversations belong to your personal space.</div></div></div>;
}
