"use client";

import { CSSProperties, FormEvent, useEffect, useRef, useState } from "react";
import { api, isAbortError, savedToken, streamChat } from "@/lib/api";
import { takeSharedText } from "@/lib/shareRouting";
import styles from "./page.module.css";
import { loadCustomVoices, loadSelectedVoice, referenceIdFor, saveSelectedVoice, useLiveVoice } from "@/lib/voices";
import { detectVoiceAction, extractSentences, fishWaitMs, isPureVoiceCommand } from "@/lib/voiceLogic";

type ChatMessage = { id: number; role: "user" | "assistant"; content: string; audioNote?: string; pending?: boolean; failed?: boolean; retryText?: string; spokenReply?: boolean };
type HistoryMessage = { id?: number; role: string; content: string; created_at?: string };
type VoiceResponse = { audio_base64?: string | null; format?: string | null; provider?: string | null; tts_provider?: string | null; formats?: { mp3?: string; ogg?: string; m4a?: string } | null; audio_error?: string | null };
type FishOutcome = { url: string; blob?: Blob; error: string };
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
function makeAudioBlob(value: string, format?: string | null) {
  const match = value.match(/^data:([^;,]+)?;base64,([\s\S]*)$/);
  const raw = (match ? match[2] : value).replace(/\s/g, "");
  const mimeByFormat: Record<string, string> = { mp3: "audio/mpeg", ogg: "audio/ogg", opus: "audio/ogg; codecs=opus", wav: "audio/wav", m4a: "audio/mp4" };
  const mime = match?.[1] || mimeByFormat[(format || "mp3").toLowerCase()] || "audio/mpeg";
  let bytes: Uint8Array<ArrayBuffer>;
  try {
    bytes = Uint8Array.from(atob(raw), character => character.charCodeAt(0)) as Uint8Array<ArrayBuffer>;
  } catch {
    throw new Error("Fish returned audio that was not valid base64.");
  }
  if (bytes.length < 256) {
    throw new Error(`Fish returned only ${bytes.length} bytes of audio.`);
  }
  // Keep the Blob itself: WebAudio decodeAudioData(buffer) is the
  // autoplay-proof playback path, the object URL is the element path.
  const blob = new Blob([bytes], { type: mime });
  return { url: URL.createObjectURL(blob), blob };
}
function safeVoiceReason(error: unknown): string {
  const message = error instanceof Error ? error.message : String(error || "");
  return message.replace(/\s+/g, " ").trim().slice(0, 180)
    || "unknown voice error";
}

export default function AIPage() {
  const [messages, setMessages] = useState<ChatMessage[]>([]); const [input, setInput] = useState(""); const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  const [voiceId, setVoiceId] = useState("aria");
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
  const busyRef = useRef(false); const queuedRef = useRef<{ text: string; spoken: boolean } | null>(null); const liveRef = useRef(false);
  // Spoken replies are an app action the user/model conversation can
  // switch: Live turns it on, "voice off" turns it off while live
  // listening continues, "voice on" turns it back on for typed too.
  const spokenRepliesRef = useRef(false);
  const speechGenRef = useRef(0);
  // Fish generation can legitimately take up to 20s when the browser
  // has no speech voices. Track it explicitly so the composer shows
  // "Generating voice…" (and Interrupt) instead of looking idle, and
  // keep every in-flight Fish controller so Interrupt / voice-off /
  // End live abort the request immediately rather than at timeout.
  const [voiceGenerating, setVoiceGenerating] = useState(false);
  const voiceGeneratingRef = useRef(0);
  const fishControllersRef = useRef(new Set<AbortController>());
  // Live voice: continuous listening, pause-to-send, auto-play reply,
  // talk-over/tap barge-in. Dictation updates the composer as you talk.
  const live = useLiveVoice({
    // Live utterances always get a spoken reply automatically;
    // dictation only sends text. No Voice on/off switch exists.
    // Live turns spoken replies on; "voice off" turns them off
    // while listening continues; explicit voice-on also covers
    // typed/dictated replies until switched off or live ends.
    onSend: text => { void send(undefined, text,
      spokenRepliesRef.current); },
    onDictation: text => setInput(text),
    onInterrupt: () => { cancelVoiceGeneration(); },
  });
  useEffect(() => { liveRef.current = live.live; }, [live.live]);
  const speaking = live.speaking;
  const nextId = useRef(1); const request = useRef<AbortController | null>(null);
  const frame = useRef<number | null>(null);
  useEffect(() => {
    const prompt = localStorage.getItem("pa_prompt"); if (prompt) { setInput(prompt); localStorage.removeItem("pa_prompt"); }
    localStorage.removeItem("pa_chat_voice_enabled");
    setVoiceId(loadSelectedVoice());
    if (new URLSearchParams(window.location.search).get("history") === "1") void openHistory();
    const voiceSync = () => { setVoiceId(loadSelectedVoice()); };
    const focusComposer = () => requestAnimationFrame(() => inputRef.current?.focus());
    window.addEventListener("pa-voice-change", voiceSync);
    window.addEventListener("pa-focus-composer", focusComposer);
    return () => { window.removeEventListener("pa-voice-change", voiceSync); window.removeEventListener("pa-focus-composer", focusComposer); request.current?.abort(); if (frame.current) cancelAnimationFrame(frame.current); urls.current.forEach(URL.revokeObjectURL); };
  }, []);
  // Instant while a reply streams in (smooth-scrolling per token judders);
  // smooth for the settled thread.
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: busy ? "auto" : "smooth", block: "end" }); }, [messages, busy]);

  // Composer anchored at the BOTTOM (never screen centre) and, when
  // the iOS keyboard opens, fixed directly above it. iOS Safari
  // shrinks visualViewport and shifts offsetTop while the layout
  // viewport (and position:fixed) stays put, so bottom-based pinning
  // left the composer hidden behind the keyboard on Musk's device
  // (2027-01-01 screenshots). Anchor by TOP instead: visible bottom
  // edge = vv.offsetTop + vv.height; composer top = that minus its
  // height minus 10px. Recompute on vv resize/scroll, window resize,
  // focus in/out, and poll briefly after focus while iOS animates
  // the keyboard in. Keyboard closed: inline position cleared and
  // the composer returns to its sticky bottom place above the nav.
  useEffect(() => {
    if (!window.visualViewport) return;
    let raf = 0;
    let poll = 0;
    const update = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        const form = composerRef.current;
        const root = rootRef.current;
        const vv = window.visualViewport;
        if (!form || !root || !vv) return;
        const keyboard = Math.max(0, window.innerHeight - vv.height);
        const focused = form.contains(document.activeElement);
        if (keyboard > 80 && focused) {
          const column = root.getBoundingClientRect();
          if (!form.classList.contains(styles.composerKeyboard)) {
            form.dataset.composerWidth = String(form.getBoundingClientRect().width);
          }
          const width = Math.min(820, column.width, Number(form.dataset.composerWidth) || column.width);
          form.classList.add(styles.composerKeyboard);
          form.style.setProperty("left", `${column.left + (column.width - width) / 2}px`, "important");
          form.style.setProperty("width", `${width}px`, "important");
          form.style.setProperty("top", `${vv.offsetTop + vv.height - form.offsetHeight - 10}px`, "important");
          form.style.setProperty("bottom", "auto", "important");
          root.style.setProperty("--composer-space", `${form.offsetHeight + 18}px`);
          root.classList.add(styles.keyboardOpen);
        } else {
          form.classList.remove(styles.composerKeyboard);
          form.style.removeProperty("left");
          form.style.removeProperty("width");
          form.style.removeProperty("top");
          form.style.removeProperty("bottom");
          delete form.dataset.composerWidth;
          root.classList.remove(styles.keyboardOpen);
          root.style.removeProperty("--composer-space");
        }
      });
    };
    const onFocus = () => {
      update();
      window.clearInterval(poll);
      let ticks = 0;
      poll = window.setInterval(() => { update(); if (++ticks > 14) window.clearInterval(poll); }, 50);
    };
    update();
    window.visualViewport.addEventListener("resize", update);
    window.visualViewport.addEventListener("scroll", update);
    window.addEventListener("resize", update);
    window.addEventListener("orientationchange", update);
    document.addEventListener("focusin", onFocus);
    document.addEventListener("focusout", onFocus);
    return () => {
      cancelAnimationFrame(raf);
      window.clearInterval(poll);
      window.visualViewport?.removeEventListener("resize", update);
      window.visualViewport?.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
      window.removeEventListener("orientationchange", update);
      document.removeEventListener("focusin", onFocus);
      document.removeEventListener("focusout", onFocus);
    };
  }, []);

  function patchMessage(id: number, patch: Partial<ChatMessage>) {
    setMessages(prev => prev.map(item => item.id === id ? { ...item, ...patch } : item));
  }
  function beginVoiceGeneration(controller: AbortController) {
    fishControllersRef.current.add(controller);
    voiceGeneratingRef.current++;
    setVoiceGenerating(true);
  }
  function endVoiceGeneration(controller: AbortController) {
    // After a cancel the set/count were already cleared; a late
    // finally from the cancelled request must not decrement a newer
    // generation's count.
    if (!fishControllersRef.current.delete(controller)) return;
    voiceGeneratingRef.current = Math.max(0, voiceGeneratingRef.current - 1);
    setVoiceGenerating(voiceGeneratingRef.current > 0);
  }
  /** Interrupt / voice-off / End live / Stop: invalidate pending
   *  speech AND abort in-flight Fish requests now, clearing the
   *  generating status immediately. */
  function cancelVoiceGeneration() {
    speechGenRef.current++;
    fishControllersRef.current.forEach(controller => controller.abort());
    fishControllersRef.current.clear();
    voiceGeneratingRef.current = 0;
    setVoiceGenerating(false);
  }
  /** Race one Fish request against its deadline. The deadline is
   *  measured from generation start: 3s first sentence (8s later)
   *  when browser speech has real voices to fall back to, but 20s
   *  first / 12s later when it does not — there, cutting Fish short
   *  would leave no playable audio at all. Availability is probed
   *  while Fish generates, so a fast Fish reply never waits on it. */
  async function awaitFishOutcome(
    fish: Promise<FishOutcome>, firstSentence: boolean,
  ): Promise<FishOutcome> {
    const startedAt = Date.now();
    let settled = false;
    let timer: number | undefined;
    const timeout = live.browserSpeechAvailable()
      .catch(() => false)
      .then(available => new Promise<FishOutcome>(resolve => {
        if (settled) return;
        const waitMs = fishWaitMs(firstSentence, available);
        const remainingMs = Math.max(0, startedAt + waitMs - Date.now());
        timer = window.setTimeout(() => resolve({ url: "",
          error: `Live voice took longer than ${waitMs / 1000}s` }), remainingMs);
      }));
    try {
      return await Promise.race([fish, timeout]);
    } finally {
      settled = true;
      if (timer !== undefined) window.clearTimeout(timer);
    }
  }
  function stopRequest() { cancelVoiceGeneration(); live.stopSpeaking(); request.current?.abort(); }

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


  /** One live-TTS request (server: Gemini primary, Aura/Groq
   *  alongside, Fish staggered) raced against its deadline. */
  async function generateLiveAudio(text: string, token: string,
      firstSentence: boolean): Promise<FishOutcome> {
    const controller = new AbortController();
    beginVoiceGeneration(controller);
    try {
      const request: Promise<FishOutcome> = (async () => {
        const referenceId = referenceIdFor(voiceId);
        const result = await api<VoiceResponse>("/voice", {
          method: "POST",
          body: JSON.stringify({ text, preview: true, mode: "live",
            ...(referenceId ? { reference_id: referenceId } : {}) }),
          timeoutMs: 15_000, signal: controller.signal,
        }, token);
        const encoded = result.audio_base64?.trim()
          || result.formats?.mp3 || "";
        if (!encoded) throw new Error(result.audio_error
          || "Live voice returned no audio.");
        return { ...makeAudioBlob(encoded, result.format || "mp3"), error: "" };
      })().catch(error => ({ url: "", error: safeVoiceReason(error) }));
      const outcome = await awaitFishOutcome(request, firstSentence);
      if (!outcome.url) controller.abort();
      return outcome;
    } finally {
      endVoiceGeneration(controller);
    }
  }

  /** Speak the short confirmation. Server audio first; browser
   *  speech only when it really has voices, otherwise one server
   *  retry -- never a voiceless browser-speech failure note. */
  async function speakConfirmation(text: string, replyId: number,
      token: string, speechGen: number) {
    const current = () => speechGen === speechGenRef.current
      && spokenRepliesRef.current;
    for (let attempt = 0; attempt < 2; attempt++) {
      const outcome = await generateLiveAudio(text, token, true);
      if (!current()) return;
      if (outcome.url) {
        urls.current.push(outcome.url);
        const played = await live.playReply(outcome.url, text,
          outcome.blob, { browserFallback: false });
        if (played.ok || played.reason === "interrupted"
          || !current()) return;
        if (attempt === 0) continue;
        patchMessage(replyId, { audioNote:
          `Voice is on, but audio couldn't play here — ${played.reason}. Tap Live or Send, then ask again.` });
        return;
      }
      if (attempt === 0
        && !(await live.browserSpeechAvailable().catch(() => false))) {
        continue; // retry server once; browser has no voices
      }
      if (attempt === 0) {
        const spoken = await live.speakBrowser(text);
        if (spoken.ok || spoken.reason === "interrupted"
          || !current()) return;
        patchMessage(replyId, { audioNote:
          `Voice is on, but couldn't play audio — live voice: ${outcome.error}; browser speech: ${spoken.reason}. Tap Live or Send, then ask again.` });
        return;
      }
      patchMessage(replyId, { audioNote:
        `Voice is on, but couldn't play audio — live voice: ${outcome.error}. Tap Live or Send, then ask again.` });
      return;
    }
  }

  async function send(event?: FormEvent, text = input,
      spoken = spokenRepliesRef.current, userGesture = Boolean(event)) {
    event?.preventDefault(); const message = text.trim(); if (!message) return;
    // CRITICAL (typed "voice on" / Paris failures): unlock audio
    // synchronously in the Send/Enter tap itself. Previously only
    // Live/Dictate unlocked, so a typed command's confirmation was
    // attempted seconds later with no user activation and both
    // element play() and speechSynthesis were blocked on iOS/Chrome.
    if (userGesture) live.unlockAudio();
    // App actions execute deterministically, whatever the model
    // would say: voice on/off and end-live are real switches.
    const action = detectVoiceAction(message);
    if (action === "voice-on") { spokenRepliesRef.current = true; spoken = true; }
    if (action === "voice-off") {
      spokenRepliesRef.current = false; spoken = false;
      cancelVoiceGeneration(); live.stopSpeaking();
    }
    if (action === "end-live") {
      spokenRepliesRef.current = false; spoken = false;
      endLiveFromComposer();
    }
    if (action && isPureVoiceCommand(message) && !busyRef.current) {
      const token = savedToken();
      const confirmation = action === "voice-on"
        ? "Voice on."
        : action === "voice-off"
          ? "Voice off."
          : "Live ended.";
      const userId = nextId.current++; const replyId = nextId.current++;
      setInput(""); setError("");
      setMessages(prev => [...prev,
        { id: userId, role: "user", content: message },
        { id: replyId, role: "assistant", content: confirmation,
          spokenReply: action === "voice-on" }]);
      if (action === "voice-on" && token) {
        cancelVoiceGeneration();
        const speechGen = speechGenRef.current;
        void speakConfirmation(confirmation, replyId, token, speechGen);
      }
      return;
    }
    if (busyRef.current) { queuedRef.current = { text: message, spoken }; return; } // talked over thinking: send next
    const token = savedToken(); if (!token) { setError("You’re not signed in. Sign in again to chat."); return; }
    // Optimistic: the question and an empty reply bubble appear instantly;
    // streamed deltas fill the bubble in place.
    const userId = nextId.current++; const replyId = nextId.current++;
    setInput(""); setError("");
    setMessages(prev => [...prev,
      { id: userId, role: "user", content: message },
      { id: replyId, role: "assistant", content: "", pending: true, retryText: message, spokenReply: spoken }]);
    busyRef.current = true; setBusy(true);
    const controller = new AbortController(); request.current = controller;
    let raw = "";
    const flush = () => { frame.current = null; patchMessage(replyId, { content: cleanReply(raw) }); };
    // Text ALWAYS streams first and completes on its own. In live
    // mode each finished sentence is sent to TTS in the background
    // and queued for speech — Fish latency can never hold the text
    // reply, the Thinking state, or the next message hostage again
    // (that blocking /voice-chat await was the >60s regression).
    cancelVoiceGeneration();
    const speechGen = speechGenRef.current;
    let spokenSeen = 0;
    let speechTail = "";
    // Sentence TTS prefetches in parallel (bounded 3) while
    // playback stays strictly in order, so a long reply does not
    // serially wait generate->play->generate->play per sentence.
    let playbackChain: Promise<void> = Promise.resolve();
    let sentenceIndex = 0;
    let generationSlots = 3;
    const generationWaiters: Array<() => void> = [];
    const acquireGenerationSlot = () => new Promise<void>(resolve => {
      if (generationSlots > 0) { generationSlots--; resolve(); }
      else generationWaiters.push(resolve);
    });
    const releaseGenerationSlot = () => {
      const next = generationWaiters.shift();
      if (next) next(); else generationSlots++;
    };
    const speechState = {
      serverSucceeded: false, browserSucceeded: false,
      failedParts: 0,
    };
    const browserAvailable = live.browserSpeechAvailable()
      .catch(() => false);
    const currentSpeech = () => speechGen === speechGenRef.current
      && spokenRepliesRef.current;
    const notePartial = () => {
      if (!currentSpeech()) return;
      patchMessage(replyId, { audioNote: speechState.failedParts
        ? (speechState.serverSucceeded || speechState.browserSucceeded
          ? "Voice reply was partial — part of it couldn't play. The text above is complete."
          : "Couldn't play the voice reply. The text above is complete; tap Live or Send, then ask again.")
        : undefined });
    };
    const queueSentence = (sentence: string) => {
      const text = sentence.trim();
      if (!text) return;
      const firstSentence = sentenceIndex++ === 0;
      // Prefetch starts now (bounded 3), ahead of playback order.
      const generation = (async (): Promise<FishOutcome> => {
        await acquireGenerationSlot();
        try {
          if (!currentSpeech()) return { url: "", error: "interrupted" };
          return await generateLiveAudio(text, token, firstSentence);
        } finally {
          releaseGenerationSlot();
        }
      })();
      playbackChain = playbackChain.then(async () => {
        if (!currentSpeech()) return;
        let outcome = await generation;
        for (let attempt = 0; attempt < 2; attempt++) {
          if (!currentSpeech()) return;
          if (outcome.url) {
            urls.current.push(outcome.url);
            const played = await live.playReply(outcome.url, text,
              outcome.blob, { browserFallback: false });
            if (played.ok) {
              speechState.serverSucceeded = true;
              notePartial();
              return;
            }
            if (played.reason === "interrupted" || !currentSpeech()) return;
            outcome = { url: "", error: played.reason || "playback failed" };
          }
          // This sentence failed. Once server audio has succeeded
          // for this reply, browser speech must not take over or
          // claim failure (production: opening heard, then a
          // browser no-voices error and silence) -- retry the
          // server once, then report an honest partial reply.
          if (attempt === 0 && (speechState.serverSucceeded
            || !(await browserAvailable))) {
            await acquireGenerationSlot();
            try {
              outcome = await generateLiveAudio(text, token, false);
            } finally {
              releaseGenerationSlot();
            }
            continue;
          }
          if (!speechState.serverSucceeded
            && await browserAvailable) {
            const spokenResult = await live.speakBrowser(text);
            if (spokenResult.ok) {
              speechState.browserSucceeded = true;
              notePartial();
              return;
            }
            if (spokenResult.reason === "interrupted"
              || !currentSpeech()) return;
          }
          speechState.failedParts++;
          notePartial();
          return;
        }
      });
    };
    const feedSpeech = (accumulated: string, final = false) => {
      if (!spoken) return;
      const clean = cleanReply(accumulated);
      const fresh = clean.slice(spokenSeen);
      spokenSeen = Math.max(spokenSeen, clean.length);
      const { sentences, rest } = extractSentences(speechTail + fresh, final);
      speechTail = rest;
      sentences.forEach(queueSentence);
    };
    try {
      const result = await streamChat(message, token, {
        signal: controller.signal,
        onDelta: (_delta, accumulated) => {
          raw = accumulated;
          feedSpeech(accumulated);
          if (!frame.current) frame.current = requestAnimationFrame(flush);
        },
      });
      if (frame.current) { cancelAnimationFrame(frame.current); frame.current = null; }
      const reply = cleanReply(result.reply || raw)
        || "Your AI returned an empty reply.";
      feedSpeech(result.reply || raw, true);
      // Done the moment text is done — TTS continues async.
      patchMessage(replyId, { content: reply, pending: false });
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
      const queued = queuedRef.current; queuedRef.current = null;
      if (queued) void send(undefined, queued.text, queued.spoken);
    }
  }

  function retry(message: ChatMessage) {
    if (busy || !message.retryText) return;
    setMessages(prev => prev.filter(item => item.id !== message.id && item.id !== message.id - 1));
    live.unlockAudio();
    void send(undefined, message.retryText, Boolean(message.spokenReply && spokenRepliesRef.current), true);
  }

  function startLiveFromComposer() {
    // Clicking Live is the switch: voice replies turn on themselves.
    live.unlockAudio();
    setError("");
    liveRef.current = true;
    spokenRepliesRef.current = true;
    live.startLive();
  }
  function endLiveFromComposer() {
    liveRef.current = false;
    spokenRepliesRef.current = false;
    cancelVoiceGeneration();
    live.stopLive();
  }
  function toggleDictation() {
    live.unlockAudio();
    if (live.dictating) { live.stopDictation(); return; }
    setError("");
    live.startDictation();
  }

  const voiceActive = speaking || voiceGenerating || live.live || live.dictating || live.transcribing;
  const voiceStatus = speaking ? "Speaking — talk or tap Interrupt to cut in"
    : voiceGenerating ? "Generating voice…"
    : live.transcribing ? "Transcribing…"
    : busy && live.live ? "Thinking…"
    : live.live ? "Live — listening, pause to send"
    : live.dictating ? "Dictating — tap Stop & send when finished"
    : "";
  const sideChats=[...history].reverse().filter(m=>m.role==="user"&&m.content.toLowerCase().includes(sideSearch.toLowerCase()));
  // Plain full-screen chat, like Muse: no cards anywhere. Messages flow
  // on the page itself, composer pinned at the bottom, history in sidebar.
  return <div ref={rootRef} className={`chat-page muse-chat plain-chat ${styles.root}`}>
  <div className={`plain-chat-top ${styles.chatTop}`}>
    <button type="button" className="muse-hamburger" aria-label="Open menu" aria-expanded={sidebarOpen} onClick={()=>{setSidebarOpen(true); void loadHistory();}}>☰</button>
    <span className={`plain-chat-title ${styles.chatTitle}`}>
      <img className={styles.titleOrb} src="/musk-ai-orb.webp" alt="" width={547} height={485} />
      <span className={styles.titleText}><b>Chat with T-Wise</b><small>MUSK AI</small></span>
    </span>
    <span className={styles.topActions}>
      <button type="button" className={styles.historyPill} aria-expanded={historyOpen}
        onClick={()=>{setSidebarOpen(true); setHistoryOpen(true); void loadHistory();}}>History</button>
      <button type="button" className={styles.newChat} aria-label="New chat" title="New chat"
        onClick={()=>{setMessages([]);setInput("");requestAnimationFrame(()=>inputRef.current?.focus());}}>+</button>
    </span>
  </div>
  {sidebarOpen&&<><button type="button" className="muse-scrim" aria-label="Close menu" onClick={()=>setSidebarOpen(false)}/>
  <aside className="muse-sidebar" aria-label="Chat menu">
    <div className="muse-side-brand"><img className={styles.titleOrb} src="/musk-ai-orb.webp" alt="" width={547} height={485} /><b>Musk AI</b><button type="button" aria-label="Close menu" onClick={()=>setSidebarOpen(false)}>×</button></div>
    <div className="muse-side-search muse-side-search-top premium-side-new"><button type="button" aria-label="New chat" title="New chat" onClick={()=>{setMessages([]);setInput("");setSidebarOpen(false);requestAnimationFrame(()=>inputRef.current?.focus());}}>✎ New chat</button></div><div className="muse-side-scroll">
      <div className="muse-side-label">TABS</div>
      <nav className="muse-side-nav">
        <a className="active" href="/dashboard/ai">Main chat</a>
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
        <a href="/dashboard">Home</a>
      </nav>
      <div className="premium-studio-dropdown">
        <button type="button" className="premium-studio-button" aria-expanded={studioOpen} aria-controls="ai-studio-panel" onClick={()=>setStudioOpen(!studioOpen)}>
          <span>Studio</span><span className="premium-studio-pill">{studioOpen ? "Close" : "Open"}</span>
        </button>
        {studioOpen && <div className="premium-studio-panel" id="ai-studio-panel">
          <a href="/dashboard/studio/voice"><span>Voice Studio</span><span className={styles.openPill}>Open</span></a>
          <a href="/dashboard/studio/reply"><span>Smart Reply</span><span className={styles.openPill}>Open</span></a>
          <a href="/dashboard/studio/image"><span>Image Studio</span><span className={styles.openPill}>Open</span></a>
        </div>}
      </div>
    </div>
    <div className="muse-settings-bar"><a href="/dashboard/settings">Settings</a><a href="/dashboard/settings#voices">Voices</a><a href="/dashboard/settings#profile">Profile</a></div>
  </aside></>}
  <div className="plain-thread">
    {messages.length === 0
      ? <div className="chat-welcome plain-welcome"><h2>What’s on your mind?</h2><div className="plain-suggestions">{ideas.map(idea => <button key={idea} type="button" onClick={() => void send(undefined, idea, spokenRepliesRef.current, true)}>{idea}</button>)}</div></div>
      : <div className="message-list plain-messages">{messages.map(m => <div className={`chat-message plain-message ${m.role}`} key={m.id}>
          {m.pending && !m.content
            ? <p className="typing" aria-label="Your AI is thinking"><i/><i/><i/></p>
            : m.content ? <p>{m.content}{m.pending ? " ▍" : ""}</p> : null}
          {m.role === "assistant" && (m.audioNote || m.failed) && <div className="voice-turn-controls">{m.failed && !busy && <button type="button" onClick={() => retry(m)}>↻ Retry</button>}{m.audioNote && <small className="voice-audio-note">{m.audioNote}</small>}</div>}
        </div>)}<div ref={bottom}/></div>}
  </div>
  {voiceActive && <div className={styles.liveOrbStage} aria-hidden="true">
    <VoiceOrb level={live.audioLevel} active={voiceActive} speaking={speaking || voiceGenerating}/>
  </div>}
  {error && <div className="plain-error" role="alert">{error}</div>}
  <form ref={composerRef} className="chat-composer muse-composer plain-composer composer-with-voice" onSubmit={e => send(e)}>
    {(voiceActive || live.micError || live.micNote) && <div className="composer-voice-status" role="status" aria-live="polite">
      {voiceActive && <VoiceOrb level={live.audioLevel} active={voiceActive} speaking={speaking || voiceGenerating}/>}
      <span><b>{voiceStatus}</b>{(live.heard || live.interim) && <span className="voice-live-transcript"> {live.heard}{live.interim && <em>{live.heard ? " " : ""}{live.interim}</em>}</span>}{(live.micError || live.micNote) && <small> {live.micError || live.micNote}</small>}</span>
    </div>}
    <div className="composer-main">
    <div className="muse-plus-wrap"><button type="button" className="muse-plus" aria-label="Add" aria-expanded={plusOpen} onClick={()=>setPlusOpen(o=>!o)}>+</button>{plusOpen&&<div className="muse-plus-menu"><a href="/dashboard/studio/voice">Voice note<span className={styles.openPill}>Open</span></a><a href="/dashboard/studio/reply">Smart Reply<span className={styles.openPill}>Open</span></a><a href="/dashboard/studio/image">Image Studio<span className={styles.openPill}>Open</span></a></div>}</div>
    <textarea ref={inputRef} value={input} onChange={e => setInput(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(undefined, input, spokenRepliesRef.current, true); } }} placeholder={live.live ? "Live voice is listening — or type here…" : live.dictating ? "Dictating… tap Stop & send when finished" : "Ask T-Wise..."} rows={1}/>
    <div className="composer-voice-actions" aria-label="Voice controls">
      {!live.dictating && (live.live
        ? <button type="button" className="premium-voice-action live-on" aria-pressed={true} aria-label="End live voice" onClick={endLiveFromComposer}><WaveIcon/>End live</button>
        : <button type="button" className="premium-voice-action" aria-pressed={false} aria-label="Start live voice" onClick={startLiveFromComposer}><span className={styles.liveDot} aria-hidden="true" />Live</button>)}
      {!live.live && <button type="button" className={`premium-voice-action${live.dictating ? " live-on" : ""}`} aria-pressed={live.dictating} aria-label={live.dictating ? "Stop dictation and send" : "Dictate a message"} onClick={toggleDictation}><MicIcon/>{live.dictating ? "Stop & send" : "Dictate"}</button>}
      {(speaking || voiceGenerating) && <button type="button" className="premium-voice-action interrupt" aria-label="Interrupt the voice reply" onClick={() => { cancelVoiceGeneration(); live.stopSpeaking(); }}>Interrupt</button>}
    </div>
    {busy ? <button type="button" className="send-button plain-send premium-send" onClick={stopRequest} aria-label="Stop generating"><svg className="premium-send-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><rect x="6" y="6" width="12" height="12" rx="2.5" fill="currentColor"/></svg></button> : <button className="send-button plain-send premium-send" disabled={!input.trim()} aria-label="Send message"><PaperPlaneIcon/></button>}
    </div>
  </form>
  </div>;
}
