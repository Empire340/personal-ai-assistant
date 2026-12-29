"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { api, savedToken } from "@/lib/api";
import VoicePicker from "@/components/VoicePicker";
import { loadSelectedVoice, referenceIdFor, saveSelectedVoice } from "@/lib/voices";

type SpeechAlternative = { transcript: string };
type SpeechResult = { isFinal: boolean; length: number; [index: number]: SpeechAlternative };
type SpeechResultList = { length: number; [index: number]: SpeechResult };
type SpeechEvent = Event & { resultIndex: number; results: SpeechResultList };
type SpeechErrorEvent = Event & { error: string };
interface SpeechRecognitionLike {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: SpeechEvent) => void) | null;
  onerror: ((event: SpeechErrorEvent) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
interface SpeechRecognitionConstructor { new (): SpeechRecognitionLike }
declare global { interface Window { SpeechRecognition?: SpeechRecognitionConstructor; webkitSpeechRecognition?: SpeechRecognitionConstructor } }

type Turn = { role: "user" | "assistant"; text: string; audioUrl?: string; audioNote?: string };
type VoiceResponse = { reply?: string | null; audio_base64?: string | null; format?: string | null; formats?: { mp3?: string; ogg?: string; m4a?: string } | null };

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

export default function VoiceChatPage() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [interim, setInterim] = useState("");
  const [listening, setListening] = useState(false);
  const [busy, setBusy] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [unsupported, setUnsupported] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [voiceId, setVoiceId] = useState("aria");
  const recognition = useRef<SpeechRecognitionLike | null>(null);
  const shouldSend = useRef(false);
  const finalText = useRef("");
  const busyRef = useRef(false);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const urls = useRef<string[]>([]);

  useEffect(() => { setVoiceId(loadSelectedVoice()); }, []);
  useEffect(() => () => {
    shouldSend.current = false;
    recognition.current?.abort();
    audioRef.current?.pause();
    urls.current.forEach(URL.revokeObjectURL);
  }, []);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [turns, busy]);

  async function send(text: string) {
    const message = text.trim();
    if (!message || busyRef.current) return;
    const token = savedToken();
    if (!token) { setError("You’re not signed in. Sign in again to talk with your AI."); return; }
    busyRef.current = true; setBusy(true); setError(""); setNotice(""); setInput(""); setInterim("");
    setTurns(previous => [...previous, { role: "user", text: message }]);
    try {
      const referenceId = referenceIdFor(voiceId);
      const result = await api<VoiceResponse>("/voice-chat", { method: "POST", body: JSON.stringify({ text: message, ...(referenceId ? { reference_id: referenceId } : {}) }) }, token);
      const reply = cleanReply(typeof result.reply === "string" && result.reply.trim() ? result.reply : "Your AI returned an empty text reply.");
      let audioUrl: string | undefined; let audioNote: string | undefined;
      const encoded = result.audio_base64?.trim() || result.formats?.mp3 || result.formats?.ogg || result.formats?.m4a || "";
      const audioFormat = result.format || (result.formats?.mp3 ? "mp3" : result.formats?.ogg ? "ogg" : result.formats?.m4a ? "m4a" : "mp3");
      if (encoded) {
        try {
          audioUrl = makeAudioUrl(encoded, audioFormat);
          urls.current.push(audioUrl);
        } catch { audioNote = "Voice audio could not be decoded here. The text reply is still available."; }
      } else audioNote = "Voice audio was not returned for this reply; this is a text reply only.";
      setTurns(previous => [...previous, { role: "assistant", text: reply, audioUrl, audioNote }]);
      if (audioUrl) {
        const player = new Audio(audioUrl); audioRef.current = player;
        player.onplay = () => setSpeaking(true);
        player.onended = () => { setSpeaking(false); if (audioRef.current === player) audioRef.current = null; };
        player.onpause = () => setSpeaking(false);
        player.play().catch(() => { setSpeaking(false); setTurns(previous => previous.map(turn => turn.audioUrl === audioUrl ? { ...turn, audioNote: "Audio playback could not start. You can try replaying it." } : turn)); });
      }
    } catch (caught) { setError(caught instanceof Error ? caught.message : "Your voice message could not be sent."); }
    finally { busyRef.current = false; setBusy(false); }
  }

  function startListening() {
    if (busy || listening) return;
    const Constructor = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Constructor) { setUnsupported(true); setNotice("Speech recognition is unsupported in this browser. Type your message below, or try a browser with speech recognition support."); return; }
    setUnsupported(false); setError(""); setNotice(""); setInterim(""); finalText.current = ""; shouldSend.current = false;
    const instance = new Constructor(); recognition.current = instance;
    instance.lang = "en-US"; instance.continuous = true; instance.interimResults = true;
    instance.onresult = event => {
      let final = ""; let pending = "";
      for (let index = 0; index < event.results.length; index++) {
        const item = event.results[index];
        if (item.isFinal) final += `${item[0].transcript} `; else pending += `${item[0].transcript} `;
      }
      finalText.current = final.trim(); setInterim(pending.trim());
    };
    instance.onerror = event => {
      shouldSend.current = false; setListening(false);
      const messages: Record<string, string> = { "not-allowed": "Microphone permission was denied. Allow microphone access in your browser settings and try again.", "service-not-allowed": "The browser’s speech recognition service is not allowed. Check browser permissions or use text input.", "no-speech": "No speech was heard. Tap the mic and try again.", network: "Speech recognition had a network problem. Check your connection or use text input." };
      setError(messages[event.error] || `Speech recognition error (${event.error}). You can still send a typed message.`);
    };
    instance.onend = () => {
      setListening(false); setInterim(""); recognition.current = null;
      if (shouldSend.current) { shouldSend.current = false; void send(finalText.current); }
      else if (!finalText.current) setNotice("No speech was heard. Try the mic again or type a message below.");
    };
    try { instance.start(); setListening(true); } catch { setError("The microphone could not start. Check browser permissions and try again."); }
  }
  function toggleMic() {
    if (!listening) { startListening(); return; }
    shouldSend.current = true;
    recognition.current?.stop();
  }
  function submit(event: FormEvent) { event.preventDefault(); void send(input); }
  function stopAudio() { audioRef.current?.pause(); audioRef.current = null; setSpeaking(false); }
  function replay(url: string) {
    stopAudio(); const player = new Audio(url); audioRef.current = player;
    player.onplay = () => setSpeaking(true); player.onended = () => { setSpeaking(false); if (audioRef.current === player) audioRef.current = null; }; player.onpause = () => setSpeaking(false);
    player.play().catch(() => { setSpeaking(false); setNotice("Audio playback could not start in this browser."); });
  }

  return <div className="voice-chat-page">
    <div className="page-heading voice-chat-heading"><div><div className="eyebrow">A MOMENT TO SPEAK, A SPACE TO THINK</div><h1>Talk to <em>your AI.</em></h1><p>Say what’s on your mind, or type it out. Your words stay yours.</p></div><div className={`voice-chat-status ${listening ? "is-listening" : busy ? "is-thinking" : speaking ? "is-speaking" : ""}`}><span/> {listening ? "LISTENING" : busy ? "THINKING" : speaking ? "SPEAKING" : "READY WHEN YOU ARE"}</div></div>
    <section className="voice-chat-card">
      <div className="voice-chat-mic-wrap"><button className={`voice-chat-mic ${listening ? "listening" : ""}`} type="button" onClick={toggleMic} disabled={busy} aria-label={listening ? "Stop listening and send" : "Start listening"}><span>{listening ? "■" : "🎙"}</span></button><b>{listening ? "Tap to stop and send" : busy ? "Your AI is responding…" : "Tap the mic to speak"}</b><small>{listening ? "Your transcript appears below as you speak" : "Speech recognition uses your browser’s microphone"}</small></div>
      <VoicePicker value={voiceId} onChange={id => { setVoiceId(id); saveSelectedVoice(id); }}/>
      <div className="voice-live-transcript" aria-live="polite">{listening ? <><span>{finalText.current}</span>{interim && <em>{finalText.current ? " " : ""}{interim}</em>}{!finalText.current && !interim && <span className="transcript-placeholder">Listening for your words…</span>}</> : <span className="transcript-placeholder">Your live transcript will appear here.</span>}</div>
      {(unsupported || error || notice) && <div className={error ? "voice-chat-alert" : "voice-chat-note"} role={error ? "alert" : "status"}>{error || notice}</div>}
      <div className="voice-chat-thread" aria-live="polite">{turns.map((turn, index) => <article className={`chat-message ${turn.role}`} key={`${turn.role}-${index}`}><span className="message-avatar">{turn.role === "assistant" ? <img src="/musk-ai-logo.webp" alt=""/> : "YOU"}</span><div><small>{turn.role === "assistant" ? "PERSONAL AI" : "YOU"}</small><p>{turn.text}</p>{turn.role === "assistant" && <div className="voice-turn-controls">{turn.audioUrl && <><button type="button" onClick={() => replay(turn.audioUrl!)}>▶ Replay voice</button>{speaking && <button type="button" onClick={stopAudio}>■ Stop audio</button>}</>}{turn.audioNote && <small className="voice-audio-note">{turn.audioNote}</small>}</div>}</div></article>)}{busy && <div className="chat-message assistant"><span className="message-avatar"><img src="/musk-ai-logo.webp" alt=""/></span><div><small>PERSONAL AI · THINKING</small><p className="typing"><i/><i/><i/></p></div></div>}<div ref={bottom}/></div>
      <form className="voice-text-form" onSubmit={submit}><input value={input} onChange={event => setInput(event.target.value)} placeholder="Or type what you’d like to say…" aria-label="Message your AI"/><button type="submit" disabled={busy || !input.trim()}>Send <span>↗</span></button></form>
      <div className="voice-chat-foot">Press Enter to send <span>·</span> Voice replies play automatically when audio is returned.</div>
    </section>
  </div>;
}
