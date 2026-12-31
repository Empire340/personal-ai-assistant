import { api, savedToken } from "@/lib/api";
import { apiUpload, type UploadProgress } from "@/lib/upload";
import { isEcho as isEchoText, isSpeechLevel, normalizeSpeech, preferredRecorderMime, shouldBargeIn, shouldFinishUtterance, silenceDelayMs } from "@/lib/voiceLogic";

export type VoiceOption = { id: string; name: string; gender: "Female" | "Male"; description: string; isDefault?: boolean };

/** A real Fish voice picked from search or created by cloning. Its
 *  referenceId is sent to /voice and /voice-chat as reference_id.
 *  Persisted in this browser only (localStorage), never invented. */
export type CustomVoice = {
  referenceId: string;
  name: string;
  source: "search" | "clone" | "manual";
  state?: string;
  description?: string;
};

export type VoiceSearchResult = {
  reference_id: string;
  name: string;
  description?: string;
  tags?: string[];
  languages?: string[];
  state?: string;
  visibility?: string;
  author?: string;
  samples?: { title: string; text: string; audio: string }[];
};

export type VoiceCloneResult = {
  reference_id: string;
  name: string;
  state: string;
  ready: boolean;
  /** Server extracted the audio from an uploaded video. */
  extracted_from_video?: boolean;
  voice?: VoiceSearchResult;
};

// The one voice Musk already added: its Fish Audio voice is configured on
// the server and is shown only by name — "Elon Musk". The internal id stays
// "aria" so existing saved selections keep working; the voice ID itself is
// never rendered anywhere. Searched/cloned voices join this list by name.
export const VOICE_OPTIONS: VoiceOption[] = [
  { id: "aria", name: "Elon Musk", gender: "Male", description: "Your added voice", isDefault: true },
];

const SELECTED_KEY = "pa_voice_id";
const REFS_KEY = "pa_voice_reference_ids";
const CUSTOM_KEY = "pa_custom_voices";
/** Selected custom voices are stored as `ref:<referenceId>` so the
 *  existing preset selection key keeps working unchanged. */
const CUSTOM_PREFIX = "ref:";

export function customVoiceId(referenceId: string): string {
  return `${CUSTOM_PREFIX}${referenceId}`;
}

export function loadCustomVoices(): CustomVoice[] {
  if (typeof window === "undefined") return [];
  try {
    const parsed = JSON.parse(localStorage.getItem(CUSTOM_KEY) || "[]") as unknown;
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((voice): voice is CustomVoice =>
      Boolean(voice) && typeof voice === "object"
      && typeof (voice as CustomVoice).referenceId === "string"
      && Boolean((voice as CustomVoice).referenceId.trim())
      && typeof (voice as CustomVoice).name === "string");
  } catch {
    return [];
  }
}

/** Save (or refresh) a searched/cloned voice locally. Returns its
 *  selection id (`ref:<referenceId>`). Does not select it. */
export function saveCustomVoice(voice: CustomVoice): string {
  const referenceId = voice.referenceId.trim();
  if (typeof window !== "undefined" && referenceId) {
    const rest = loadCustomVoices().filter(item => item.referenceId !== referenceId);
    localStorage.setItem(CUSTOM_KEY, JSON.stringify([{ ...voice, referenceId }, ...rest].slice(0, 24)));
  }
  return customVoiceId(referenceId);
}

export function removeCustomVoice(referenceId: string) {
  if (typeof window === "undefined") return;
  localStorage.setItem(CUSTOM_KEY, JSON.stringify(
    loadCustomVoices().filter(item => item.referenceId !== referenceId)));
  if (localStorage.getItem(SELECTED_KEY) === customVoiceId(referenceId)) {
    localStorage.setItem(SELECTED_KEY, VOICE_OPTIONS[0].id);
  }
}

export function loadSelectedVoice(): string {
  if (typeof window === "undefined") return VOICE_OPTIONS[0].id;
  const saved = localStorage.getItem(SELECTED_KEY);
  if (saved && VOICE_OPTIONS.some(voice => voice.id === saved)) return saved;
  if (saved?.startsWith(CUSTOM_PREFIX)
    && loadCustomVoices().some(voice => customVoiceId(voice.referenceId) === saved)) return saved;
  return VOICE_OPTIONS[0].id;
}

export function saveSelectedVoice(id: string) {
  if (typeof window !== "undefined") localStorage.setItem(SELECTED_KEY, id);
}

/** Save a searched/cloned voice and make it the selected voice in
 *  both Voice Studio and Voice Chat (shared localStorage selection). */
export function selectCustomVoice(voice: CustomVoice): string {
  const id = saveCustomVoice(voice);
  saveSelectedVoice(id);
  return id;
}

export function loadVoiceReferenceIds(): Record<string, string> {
  if (typeof window === "undefined") return {};
  try {
    const parsed = JSON.parse(localStorage.getItem(REFS_KEY) || "{}") as Record<string, unknown>;
    const refs: Record<string, string> = {};
    for (const voice of VOICE_OPTIONS) {
      const value = parsed[voice.id];
      if (typeof value === "string" && value.trim()) refs[voice.id] = value.trim();
    }
    return refs;
  } catch {
    return {};
  }
}

export function saveVoiceReferenceId(voiceId: string, referenceId: string) {
  if (typeof window === "undefined") return;
  const refs = loadVoiceReferenceIds();
  if (referenceId.trim()) refs[voiceId] = referenceId.trim();
  else delete refs[voiceId];
  localStorage.setItem(REFS_KEY, JSON.stringify(refs));
}

// Reference ID to send to /voice-chat or /voice, or undefined to use the
// server-configured default voice.
export function referenceIdFor(voiceId: string): string | undefined {
  if (voiceId.startsWith(CUSTOM_PREFIX)) {
    return voiceId.slice(CUSTOM_PREFIX.length).trim() || undefined;
  }
  return loadVoiceReferenceIds()[voiceId] || undefined;
}

/** The currently selected voice as a Fish reference, if it has one
 *  (searched/cloned voice, or a preset with a saved reference ID). */
export function selectedReference(): { referenceId: string; name: string } | null {
  const selected = loadSelectedVoice();
  const referenceId = referenceIdFor(selected);
  if (!referenceId) return null;
  const custom = loadCustomVoices().find(voice => voice.referenceId === referenceId);
  return { referenceId, name: custom?.name || voiceById(selected).name };
}

export function voiceById(voiceId: string): VoiceOption {
  return VOICE_OPTIONS.find(voice => voice.id === voiceId) || VOICE_OPTIONS[0];
}


/** GET /voices/search?q= — Fish public Voice Library via our API.
 *  Throws with the server's honest error detail on failure. */
export async function searchVoices(query: string, token: string): Promise<VoiceSearchResult[]> {
  const result = await api<{ voices?: VoiceSearchResult[] }>(
    `/voices/search?q=${encodeURIComponent(query.trim())}&page_size=20`,
    { timeoutMs: 45_000 }, token);
  return Array.isArray(result.voices) ? result.voices : [];
}

/** POST /voices/clone (multipart) with real upload progress: the
 *  percentage bar tracks bytes sent, then stays at 100% "processing"
 *  while Fish creates the clone. Owner-only on the server. */
export async function cloneVoice(
  input: { name: string; file: File; consent: boolean; transcript?: string },
  token: string,
  onProgress?: (progress: UploadProgress) => void,
): Promise<VoiceCloneResult> {
  const form = new FormData();
  form.append("name", input.name.trim());
  form.append("consent", input.consent ? "true" : "false");
  if (input.transcript?.trim()) form.append("transcript", input.transcript.trim());
  form.append("audio", input.file, input.file.name);
  const data = await apiUpload<Partial<VoiceCloneResult>>("/voices/clone", form, token, {
    // Covers a 64 MB video upload + server-side audio extraction
    // (60s cap) + Fish clone creation (120s cap).
    timeoutMs: 300_000,
    onProgress,
    failureLabel: "Voice clone failed",
  });
  if (!data.reference_id) {
    throw new Error("The service did not return a cloned voice ID. Nothing was selected.");
  }
  return data as VoiceCloneResult;
}

/* ------------------------------------------------------------------ */
/* Live voice chat: continuous listening + barge-in                    */
/*                                                                     */
/* Web Speech API (SpeechRecognition) with continuous + interim       */
/* results. In live mode the mic stays on: a pause after speech       */
/* (silence timeout) sends the transcript automatically, the reply    */
/* audio auto-plays, and speaking over it (or tapping Interrupt)      */
/* stops playback while listening continues. Recognition sessions     */
/* that end on their own (Chrome does this regularly) auto-restart    */
/* while live mode is on. Dictation is the one-shot alternative:      */
/* tap to talk, tap again to send.                                     */
/*                                                                     */
/* Honest browser limits: SpeechRecognition is Chrome/Edge (and       */
/* Safari 14.1+ behind webkit prefix); Firefox does not support it.   */
/* There is no true VAD/echo-cancellation control in this API, so     */
/* silence detection is transcript-timing based and the AI's own      */
/* voice can be heard by the mic on speakers — echo matching below    */
/* ignores transcripts that match the reply being spoken, but         */
/* headphones still work best. Autoplay can still be blocked by       */
/* some browsers; starting live mode from a tap unlocks the audio     */
/* element used for replies; live replies auto-play with no replay    */
/* button, and a blocked play is reported honestly.                   */
/* ------------------------------------------------------------------ */
import { useEffect, useRef, useState } from "react";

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

function speechRecognitionConstructor(): SpeechRecognitionConstructor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionConstructor;
    webkitSpeechRecognition?: SpeechRecognitionConstructor;
  };
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
}

export function speechRecognitionSupported(): boolean {
  return speechRecognitionConstructor() !== null;
}

const RESTART_DELAY_MS = 300;

export type PlaybackResult = {
  ok: boolean;
  /** Safe, user-readable failure reason (no keys/prompts/bodies). */
  reason?: string;
  via?: "fish-webaudio" | "fish-element" | "browser-speech";
};
type PlayQueueItem = {
  url?: string; blob?: Blob; text: string; browser?: boolean;
  /** Server-audio slots set this false: once server audio is the
   *  reply's voice, a playback failure must not silently switch
   *  to (possibly voiceless) browser speech or claim failure in
   *  the composer -- the page retries the server and reports an
   *  honest partial status instead. */
  browserFallback?: boolean;
  resolve?: (result: PlaybackResult) => void;
};

export type LiveVoice = {
  live: boolean;
  listening: boolean;
  dictating: boolean;
  speaking: boolean;
  transcribing: boolean;
  /** Smoothed 0..1 level: mic input while listening/dictating,
   *  reply playback while speaking. 0 when neither is active. */
  audioLevel: number;
  /** Finalized words not yet sent (live) or dictated so far. */
  heard: string;
  interim: string;
  unsupported: boolean;
  micError: string;
  micNote: string;
  startLive: () => void;
  stopLive: () => void;
  startDictation: () => void;
  stopDictation: () => void;
  /** Unlock element + WebAudio + speechSynthesis. MUST be called
   *  synchronously inside Live/Dictate/Send tap handlers (iOS Safari
   *  and Chrome autoplay policies key off that user activation). */
  unlockAudio: () => void;
  /** Auto-play server audio; on element failure the same queue
   *  slot tries WebAudio buffer. Browser speech only when
   *  browserFallback is not false. Resolves with a safe reason. */
  playReply: (url: string, spokenText?: string, blob?: Blob,
    options?: { browserFallback?: boolean }) => Promise<PlaybackResult>;
  /** Speak via the browser's built-in speechSynthesis (Fish fallback).
   *  Queued in order with Fish audio; resolves ok only on onend. */
  speakBrowser: (text: string) => Promise<PlaybackResult>;
  /** True only when speechSynthesis exists AND reports at least one
   *  voice (waiting briefly for voiceschanged). Cloud browsers can
   *  expose the API with an empty voice list, in which case browser
   *  speech cannot be the fallback and Fish must not be cut short. */
  browserSpeechAvailable: () => Promise<boolean>;
  /** Barge-in: stop TTS now, keep listening if live. */
  stopSpeaking: () => void;
  clearMicMessages: () => void;
};

export function useLiveVoice(options: {
  /** Called with each finished utterance (live silence-send, dictation). */
  onSend: (text: string, mode: "live" | "dictation") => void;
  /** Dictation live text updates (before it is sent). */
  onDictation?: (text: string) => void;
  /** Barge-in cut the spoken reply: cancel pending TTS generation. */
  onInterrupt?: () => void;
}): LiveVoice {
  const [live, setLive] = useState(false);
  const [listening, setListening] = useState(false);
  const [dictating, setDictating] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [audioLevel, setAudioLevel] = useState(0);
  const [heard, setHeard] = useState("");
  const [interim, setInterim] = useState("");
  const [unsupported, setUnsupported] = useState(false);
  const [micError, setMicError] = useState("");
  const [micNote, setMicNote] = useState("");

  const onSendRef = useRef(options.onSend);
  onSendRef.current = options.onSend;
  const onDictationRef = useRef(options.onDictation);
  onDictationRef.current = options.onDictation;
  const onInterruptRef = useRef(options.onInterrupt);
  onInterruptRef.current = options.onInterrupt;

  const modeRef = useRef<"live" | "dictation" | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const pendingFinalRef = useRef("");
  const interimRef = useRef("");
  const silenceTimer = useRef<number | null>(null);
  const restartTimer = useRef<number | null>(null);
  const intentionalStopRef = useRef(false);
  const networkErrorsRef = useRef(0);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const playQueueRef = useRef<PlayQueueItem[]>([]);
  const playingRef = useRef(false);
  const speakingRef = useRef(false);
  const spokenTextRef = useRef("");
  const streamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const audioContextRef = useRef<AudioContext | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const vadFrameRef = useRef<number | null>(null);
  const segmentStartedRef = useRef(0);
  const speechStartedRef = useRef(0);
  const lastSpeechRef = useRef(0);
  const speechMsRef = useRef(0);
  const noiseFloorRef = useRef(0.006);
  const recorderMimeRef = useRef("");
  const finishingSegmentRef = useRef(false);
  const audioLevelRef = useRef(0);
  const audioLevelAtRef = useRef(0);
  const playbackContextRef = useRef<AudioContext | null>(null);
  const playbackAnalyserRef = useRef<AnalyserNode | null>(null);
  const playbackSourceRef = useRef<MediaElementAudioSourceNode | null>(null);
  const playbackFrameRef = useRef<number | null>(null);
  const playbackAnalyserFailedRef = useRef(false);
  const bufferSourceRef = useRef<AudioBufferSourceNode | null>(null);
  const playbackGenRef = useRef(0);
  const synthPrimedRef = useRef(false);
  const elementPrimingRef = useRef(false);

  function clearTimers() {
    if (silenceTimer.current) window.clearTimeout(silenceTimer.current);
    if (restartTimer.current) window.clearTimeout(restartTimer.current);
    silenceTimer.current = null;
    restartTimer.current = null;
  }

  function setSpeakingBoth(value: boolean) {
    speakingRef.current = value;
    setSpeaking(value);
  }

  /** Publish a smoothed, throttled 0..1 level for the orb animation.
   *  Fast attack, slower release so the orb rises with the voice and
   *  settles back down instead of jittering per sample. */
  function publishAudioLevel(raw: number, force = false) {
    const clamped = Math.max(0, Math.min(1, Number.isFinite(raw) ? raw : 0));
    const previous = audioLevelRef.current;
    const next = force ? clamped
      : previous + (clamped - previous) * (clamped > previous ? 0.55 : 0.22);
    const now = performance.now();
    if (!force && now - audioLevelAtRef.current < 48 && Math.abs(next - previous) < 0.08) {
      audioLevelRef.current = next;
      return;
    }
    if (Math.abs(next - previous) < 0.012 && !force) return;
    audioLevelRef.current = next;
    audioLevelAtRef.current = now;
    setAudioLevel(next);
  }

  function stopPlaybackMonitor() {
    if (playbackFrameRef.current) cancelAnimationFrame(playbackFrameRef.current);
    playbackFrameRef.current = null;
    if (!modeRef.current) publishAudioLevel(0, true);
  }

  function playbackContext(): AudioContext | null {
    if (playbackContextRef.current) return playbackContextRef.current;
    try {
      const AudioCtor = window.AudioContext
        || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtor) return null;
      playbackContextRef.current = new AudioCtor();
      return playbackContextRef.current;
    } catch { return null; }
  }

  async function resumePlaybackContext(timeoutMs = 700): Promise<AudioContext | null> {
    const context = playbackContext();
    if (!context) return null;
    if (context.state === "running") return context;
    try {
      await Promise.race([
        context.resume(),
        new Promise(resolve => window.setTimeout(resolve, timeoutMs)),
      ]);
    } catch { /* reported by caller via state */ }
    return (context.state as string) === "running" ? context : null;
  }

  /** Analyser for the orb. CRITICAL: a media element routed through
   *  a *suspended* AudioContext plays silently even though play()
   *  resolves and onplay fires ("Speaking" status, no sound). So the
   *  element is only routed once the context is actually running;
   *  buffer playback can use the analyser without that trap. */
  function ensurePlaybackAnalyser(player?: HTMLAudioElement): AnalyserNode | null {
    const context = playbackContext();
    if (!context || context.state !== "running") return null;
    if (!playbackAnalyserRef.current) {
      if (playbackAnalyserFailedRef.current) return null;
      try {
        const analyser = context.createAnalyser();
        analyser.fftSize = 512;
        analyser.smoothingTimeConstant = 0.72;
        analyser.connect(context.destination);
        playbackAnalyserRef.current = analyser;
      } catch {
        playbackAnalyserFailedRef.current = true;
        return null;
      }
    }
    if (player && !playbackSourceRef.current) {
      try {
        const source = context.createMediaElementSource(player);
        source.connect(playbackAnalyserRef.current);
        playbackSourceRef.current = source;
      } catch {
        // Already routed elsewhere / unsupported: element still plays
        // directly; only the level meter is unavailable.
        playbackAnalyserFailedRef.current = true;
        return null;
      }
    }
    return playbackAnalyserRef.current;
  }

  function monitorPlayback(isActive: () => boolean) {
    const analyser = ensurePlaybackAnalyser();
    if (!analyser) return; // fallback pulse in the UI
    if (playbackFrameRef.current) cancelAnimationFrame(playbackFrameRef.current);
    const data = new Float32Array(analyser.fftSize);
    const tick = () => {
      if (!speakingRef.current || !isActive()) {
        playbackFrameRef.current = null;
        if (!modeRef.current) publishAudioLevel(0, true);
        return;
      }
      analyser.getFloatTimeDomainData(data);
      let sum = 0;
      for (const value of data) sum += value * value;
      const rms = Math.sqrt(sum / data.length);
      publishAudioLevel(Math.sqrt(Math.min(1, rms / 0.28)));
      playbackFrameRef.current = requestAnimationFrame(tick);
    };
    playbackFrameRef.current = requestAnimationFrame(tick);
  }

  function stopSpeaking() {
    // Barge-in / End live: drop every queued sentence too.
    playbackGenRef.current++;
    playQueueRef.current.forEach(item =>
      item.resolve?.({ ok: false, reason: "interrupted" }));
    playQueueRef.current = [];
    try { window.speechSynthesis?.cancel(); } catch { /* unsupported */ }
    const source = bufferSourceRef.current;
    bufferSourceRef.current = null;
    if (source) {
      source.onended = null;
      try { source.stop(); } catch { /* already ended */ }
      try { source.disconnect(); } catch { /* noop */ }
    }
    const player = audioRef.current;
    if (player && !player.paused) player.pause();
    spokenTextRef.current = "";
    setSpeakingBoth(false);
    stopPlaybackMonitor();
  }

  /** Unlock every playback path inside the user's tap. Synchronous
   *  on purpose: awaiting anything first (getUserMedia, fetch) loses
   *  transient user activation on iOS Safari / Chrome, and the reply
   *  seconds later is then blocked as unsolicited autoplay. Safe to
   *  call on every Live/Dictate/Send gesture; never interrupts speech
   *  already playing. */
  function unlockAudio() {
    if (typeof window === "undefined") return;
    // 1) WebAudio: create + resume + silent buffer in the gesture.
    const context = playbackContext();
    if (context) {
      void context.resume().catch(() => undefined);
      try {
        const buffer = context.createBuffer(1, 1, context.sampleRate);
        const source = context.createBufferSource();
        source.buffer = buffer;
        source.connect(context.destination);
        source.start(0);
      } catch { /* element/synth paths may still unlock */ }
    }
    // 2) Audio element: muted silent clip on the shared element.
    //    Guarded so its async pause can never pause a real reply
    //    whose src replaced the primer in the meantime.
    if (!audioRef.current) {
      audioRef.current = new Audio();
      audioRef.current.preload = "auto";
      (audioRef.current as HTMLAudioElement & { playsInline?: boolean })
        .playsInline = true;
    }
    const player = audioRef.current;
    if (!playingRef.current && !speakingRef.current
      && !elementPrimingRef.current) {
      elementPrimingRef.current = true;
      const primer = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=";
      player.muted = true;
      player.src = primer;
      player.play().then(() => {
        elementPrimingRef.current = false;
        if (!playingRef.current && player.src === primer) player.pause();
        if (!playingRef.current) player.muted = false;
      }).catch(() => {
        elementPrimingRef.current = false;
        if (!playingRef.current) player.muted = false;
      });
    }
    // 3) speechSynthesis: iOS requires the first utterance from a
    //    gesture; also triggers async voice loading (voiceschanged).
    try {
      const synth = window.speechSynthesis;
      if (synth) {
        synth.getVoices();
        synth.resume();
        if (!synthPrimedRef.current && !synth.speaking && !synth.pending) {
          synthPrimedRef.current = true;
          const primer = new SpeechSynthesisUtterance(" ");
          primer.volume = 0;
          primer.onend = () => undefined;
          primer.onerror = () => undefined;
          synth.speak(primer);
        }
      }
    } catch { /* fallback simply unavailable */ }
  }

  function speechErrorReason(code: string): string {
    const reasons: Record<string, string> = {
      "not-allowed": "browser speech was blocked (no user gesture reached it); tap Live or Send and ask again",
      "synthesis-unavailable": "browser speech synthesis is unavailable in this browser",
      "synthesis-failed": "browser speech engine failed to synthesize",
      "audio-busy": "browser speech audio output was busy",
      "audio-hardware": "browser speech found no audio output device",
      "network": "browser speech network voice failed",
      "language-unavailable": "browser speech has no voice for this language",
      "voice-unavailable": "browser speech voice disappeared",
      "text-too-long": "browser speech text was too long",
      "invalid-argument": "browser speech rejected the utterance",
      "interrupted": "interrupted",
      "canceled": "interrupted",
    };
    return reasons[code] || `browser speech error (${code || "unknown"})`;
  }

  async function waitForVoices(
    synth: SpeechSynthesis, timeoutMs: number,
  ): Promise<SpeechSynthesisVoice[]> {
    const ready = synth.getVoices();
    if (ready.length) return ready;
    return new Promise(resolve => {
      let done = false;
      const finish = () => {
        if (done) return;
        done = true;
        synth.removeEventListener?.("voiceschanged", finish);
        window.clearInterval(poll);
        window.clearTimeout(timer);
        resolve(synth.getVoices());
      };
      const poll = window.setInterval(() => {
        if (synth.getVoices().length) finish();
      }, 100);
      const timer = window.setTimeout(finish, timeoutMs);
      synth.addEventListener?.("voiceschanged", finish);
    });
  }

  async function browserSpeechAvailable(): Promise<boolean> {
    const synth = typeof window !== "undefined"
      ? window.speechSynthesis : undefined;
    if (!synth || typeof SpeechSynthesisUtterance === "undefined") {
      return false;
    }
    try {
      // Voices load asynchronously; give voiceschanged a brief chance
      // before declaring the fallback unavailable. This runs while
      // Fish is already generating, so it adds no serial delay.
      return (await waitForVoices(synth, 1200)).length > 0;
    } catch {
      return false;
    }
  }

  async function speakBrowserOnce(
    text: string, gen: number, attempt: number,
  ): Promise<PlaybackResult> {
    const synth = typeof window !== "undefined"
      ? window.speechSynthesis : undefined;
    if (!synth || typeof SpeechSynthesisUtterance === "undefined") {
      return { ok: false, reason: "browser speech synthesis is not supported in this browser" };
    }
    // Voices load asynchronously (Chrome/cloud browsers especially):
    // speaking with an empty list can error or silently do nothing.
    const voices = await waitForVoices(synth, attempt === 0 ? 900 : 1600);
    if (gen !== playbackGenRef.current) return { ok: false, reason: "interrupted" };
    if (!voices.length) {
      return { ok: false, reason: "browser speech reported no voices (voiceschanged never delivered any)" };
    }
    return new Promise(resolve => {
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = "en-US";
      utterance.volume = 1;
      utterance.rate = 1;
      const voice = voices.find(v => v.lang?.toLowerCase() === "en-us")
        || voices.find(v => v.lang?.toLowerCase().startsWith("en"))
        || voices.find(v => v.default) || voices[0];
      if (voice) {
        utterance.voice = voice;
        if (voice.lang) utterance.lang = voice.lang;
      }
      spokenTextRef.current = normalizeSpeech(text);
      let settled = false;
      let startTimer = 0;
      let endTimer = 0;
      let resumeTimer = 0;
      const finish = (result: PlaybackResult) => {
        if (settled) return;
        settled = true;
        window.clearTimeout(startTimer);
        window.clearTimeout(endTimer);
        window.clearInterval(resumeTimer);
        resolve(result);
      };
      utterance.onstart = () => {
        setSpeakingBoth(true);
        window.clearTimeout(startTimer);
        // Watchdog: some engines fire onstart then never onend
        // (cloud browser with no audio device). Estimate generously.
        const estimateMs = Math.min(120_000,
          8_000 + text.length * 140);
        endTimer = window.setTimeout(() => {
          try { synth.cancel(); } catch { /* noop */ }
          finish({ ok: false, reason: "browser speech started but never finished (no audio output?)" });
        }, estimateMs);
      };
      // Some engines (Safari) fire onend without onstart; onend
      // without a prior error is the success signal available.
      utterance.onend = () => finish({ ok: true, via: "browser-speech" });
      utterance.onerror = event => finish({
        ok: false, reason: speechErrorReason(event.error || ""),
      });
      startTimer = window.setTimeout(() => {
        try { synth.cancel(); } catch { /* noop */ }
        finish({ ok: false, reason: "browser speech never started (blocked or no audio output)" });
      }, 2_500);
      // Chrome desktop pauses long utterances; periodic resume is
      // the standard workaround and is harmless elsewhere.
      resumeTimer = window.setInterval(() => {
        try { if (synth.speaking) synth.resume(); } catch { /* noop */ }
      }, 5_000);
      try {
        synth.resume();
        synth.speak(utterance);
      } catch (error) {
        finish({ ok: false, reason: `browser speech threw (${error instanceof Error ? error.name : "unknown"})` });
      }
    });
  }

  async function speakBrowserQueued(
    text: string, gen: number,
  ): Promise<PlaybackResult> {
    let result = await speakBrowserOnce(text, gen, 0);
    const retryable = !result.ok && result.reason !== "interrupted"
      && !result.reason?.includes("blocked")
      && !result.reason?.includes("not supported");
    if (retryable && gen === playbackGenRef.current) {
      // One retry after voiceschanged / engine reset: covers the
      // "Speaking… then couldn't speak" first-utterance failure.
      try { window.speechSynthesis?.cancel(); } catch { /* noop */ }
      await new Promise(resolve => window.setTimeout(resolve, 250));
      const second = await speakBrowserOnce(text, gen, 1);
      if (second.ok) return second;
      result = { ok: false,
        reason: `${result.reason}; retry: ${second.reason}` };
    }
    return result;
  }

  async function playBuffer(blob: Blob, gen: number): Promise<PlaybackResult> {
    const context = await resumePlaybackContext();
    if (!context) {
      return { ok: false, reason: "WebAudio context stayed suspended (autoplay policy)" };
    }
    let buffer: AudioBuffer;
    try {
      // decodeAudioData detaches the ArrayBuffer: pass a copy.
      buffer = await context.decodeAudioData(
        (await blob.arrayBuffer()).slice(0));
    } catch {
      return { ok: false, reason: "WebAudio could not decode the Fish audio" };
    }
    if (gen !== playbackGenRef.current) return { ok: false, reason: "interrupted" };
    return new Promise(resolve => {
      const source = context.createBufferSource();
      source.buffer = buffer;
      const analyser = ensurePlaybackAnalyser();
      if (analyser) source.connect(analyser);
      else source.connect(context.destination);
      bufferSourceRef.current = source;
      let settled = false;
      const finish = (result: PlaybackResult) => {
        if (settled) return;
        settled = true;
        if (bufferSourceRef.current === source) bufferSourceRef.current = null;
        try { source.disconnect(); } catch { /* noop */ }
        resolve(result);
      };
      source.onended = () => finish(gen === playbackGenRef.current
        ? { ok: true, via: "fish-webaudio" }
        : { ok: false, reason: "interrupted" });
      try {
        source.start(0);
        setSpeakingBoth(true);
        monitorPlayback(() => bufferSourceRef.current === source);
      } catch (error) {
        finish({ ok: false, reason: `WebAudio start failed (${error instanceof Error ? error.name : "unknown"})` });
      }
    });
  }

  async function playElement(item: PlayQueueItem, gen: number): Promise<PlaybackResult> {
    if (!item.url) return { ok: false, reason: "no Fish audio URL was produced" };
    if (!audioRef.current) audioRef.current = new Audio();
    const shared = audioRef.current;
    // If the shared element is routed through a suspended context it
    // would play silently; use a fresh unrouted element instead.
    const routedSuspended = Boolean(playbackSourceRef.current)
      && playbackContextRef.current?.state !== "running";
    const player = routedSuspended ? new Audio() : shared;
    (player as HTMLAudioElement & { playsInline?: boolean }).playsInline = true;
    player.muted = false;
    player.volume = 1;
    player.src = item.url;
    return new Promise(resolve => {
      let settled = false;
      let timer = 0;
      const finish = (result: PlaybackResult) => {
        if (settled) return;
        settled = true;
        window.clearTimeout(timer);
        player.onplaying = null;
        player.onended = null;
        player.onerror = null;
        resolve(result);
      };
      player.onplaying = () => {
        setSpeakingBoth(true);
        if (player === shared) {
          ensurePlaybackAnalyser(player);
          monitorPlayback(() => !player.paused && !player.ended);
        }
      };
      player.onended = () => finish(gen === playbackGenRef.current
        ? { ok: true, via: "fish-element" }
        : { ok: false, reason: "interrupted" });
      player.onerror = () => finish({
        ok: false,
        reason: `audio element error (code ${player.error?.code ?? "unknown"})`,
      });
      timer = window.setTimeout(() => {
        try { player.pause(); } catch { /* noop */ }
        finish({ ok: false, reason: "audio element never finished playing" });
      }, 180_000);
      player.play().catch((error: unknown) => {
        const name = error instanceof DOMException ? error.name
          : error instanceof Error ? error.name : "unknown";
        finish({ ok: false, reason: name === "NotAllowedError"
          ? "browser blocked audio autoplay (NotAllowedError); tap Live or Send and ask again"
          : `audio element play() rejected (${name})` });
      });
    });
  }

  async function playAudioItem(
    item: PlayQueueItem, gen: number,
  ): Promise<PlaybackResult> {
    spokenTextRef.current = normalizeSpeech(item.text);
    const reasons: string[] = [];
    // WebAudio buffer first when we have bytes: once the context was
    // unlocked in the tap it is immune to element autoplay rules.
    if (item.blob && item.blob.size > 0) {
      const buffered = await playBuffer(item.blob, gen);
      if (buffered.ok || buffered.reason === "interrupted") return buffered;
      if (buffered.reason) reasons.push(buffered.reason);
    }
    const element = await playElement(item, gen);
    if (element.ok || element.reason === "interrupted") return element;
    if (element.reason) reasons.push(element.reason);
    // Element blocked but bytes exist and buffer path was skipped
    // (e.g. context resumed late): one last WebAudio attempt.
    if (item.blob && item.blob.size > 0 && !reasons.some(r => r.includes("decode"))) {
      const buffered = await playBuffer(item.blob, gen);
      if (buffered.ok || buffered.reason === "interrupted") return buffered;
      if (buffered.reason && !reasons.includes(buffered.reason)) {
        reasons.push(buffered.reason);
      }
    }
    return { ok: false, reason: reasons.join("; ") || "audio playback failed" };
  }

  /** Sentence-by-sentence playback queue: live replies speak each
   *  finished sentence while the model/TTS produce the next. No
   *  replay button anywhere — speech just happens, until End live
   *  or barge-in clears the queue. A failed Fish sentence falls
   *  back to browser speech in the SAME queue slot (order kept). */
  async function pumpPlayQueue() {
    if (playingRef.current) return;
    playingRef.current = true;
    try {
      while (playQueueRef.current.length) {
        const item = playQueueRef.current.shift()!;
        const gen = playbackGenRef.current;
        let result: PlaybackResult;
        if (item.browser) {
          result = await speakBrowserQueued(item.text, gen);
        } else {
          result = await playAudioItem(item, gen);
          if (!result.ok && result.reason !== "interrupted"
            && item.browserFallback !== false
            && item.text.trim() && gen === playbackGenRef.current) {
            const browser = await speakBrowserQueued(item.text, gen);
            result = browser.ok ? browser : { ok: false,
              reason: `Fish audio: ${result.reason}; browser speech: ${browser.reason}` };
          }
        }
        // No composer failure note here: the page owns reply-level
        // status (a later sentence failing after audible server
        // audio is a partial reply, not "couldn't play audio",
        // and a browser no-voices error must never overwrite it).
        void result;
        item.resolve?.(result);
        if (gen !== playbackGenRef.current) break;
      }
    } finally {
      playingRef.current = false;
      if (!playQueueRef.current.length) {
        spokenTextRef.current = "";
        setSpeakingBoth(false);
        stopPlaybackMonitor();
      } else {
        void pumpPlayQueue();
      }
    }
  }

  function playReply(
    url: string, spokenText = "", blob?: Blob,
    options?: { browserFallback?: boolean },
  ): Promise<PlaybackResult> {
    return new Promise(resolve => {
      playQueueRef.current.push({ url, blob, text: spokenText,
        browserFallback: options?.browserFallback, resolve });
      void pumpPlayQueue();
    });
  }

  function speakBrowser(text: string): Promise<PlaybackResult> {
    const clean = text.trim();
    if (!clean) return Promise.resolve({ ok: false, reason: "nothing to speak" });
    if (typeof window === "undefined" || !window.speechSynthesis
      || typeof SpeechSynthesisUtterance === "undefined") {
      return Promise.resolve({ ok: false,
        reason: "browser speech synthesis is not supported in this browser" });
    }
    return new Promise(resolve => {
      playQueueRef.current.push({ text: clean, browser: true, resolve });
      void pumpPlayQueue();
    });
  }

  function flushPending() {
    const text = (pendingFinalRef.current || interimRef.current).trim();
    pendingFinalRef.current = "";
    interimRef.current = "";
    setHeard("");
    setInterim("");
    if (text) onSendRef.current(text, modeRef.current === "live" ? "live" : "dictation");
    return text;
  }

  function scheduleSilenceSend() {
    if (silenceTimer.current) window.clearTimeout(silenceTimer.current);
    if (modeRef.current !== "live") return;
    const delay = silenceDelayMs(
      Boolean(pendingFinalRef.current.trim()), Boolean(interimRef.current.trim()));
    if (delay === null) return;
    silenceTimer.current = window.setTimeout(() => {
      silenceTimer.current = null;
      if (modeRef.current === "live") flushPending();
    }, delay);
  }

  function isEcho(text: string): boolean {
    return isEchoText(text, spokenTextRef.current, speakingRef.current);
  }


  async function blobToBase64(blob: Blob): Promise<string> {
    const bytes = new Uint8Array(await blob.arrayBuffer());
    let binary = "";
    for (let i = 0; i < bytes.length; i += 0x8000) {
      binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    }
    return btoa(binary);
  }

  async function transcribeBlob(blob: Blob): Promise<string> {
    const token = savedToken();
    if (!token) throw new Error("Sign in again to use live voice.");
    const result = await api<{ transcript?: string }>("/transcribe", {
      method: "POST",
      body: JSON.stringify({ audio_base64: await blobToBase64(blob), mime_type: blob.type || recorderMimeRef.current || "audio/webm" }),
      timeoutMs: 60_000,
    }, token);
    return (result.transcript || "").trim();
  }

  function stopVad() {
    if (vadFrameRef.current) cancelAnimationFrame(vadFrameRef.current);
    vadFrameRef.current = null;
    if (!speakingRef.current) publishAudioLevel(0, true);
  }

  function monitorVad() {
    stopVad();
    const analyser = analyserRef.current;
    if (!analyser) return;
    const data = new Float32Array(analyser.fftSize);
    const tick = () => {
      if (!modeRef.current || intentionalStopRef.current) return;
      analyser.getFloatTimeDomainData(data);
      let sum = 0;
      for (const value of data) sum += value * value;
      const rms = Math.sqrt(sum / data.length);
      // Orb follows the real mic level (above the adaptive noise floor).
      publishAudioLevel(Math.sqrt(Math.max(0, Math.min(1,
        (rms - noiseFloorRef.current) / 0.2))));
      const now = performance.now();
      if (!isSpeechLevel(rms, noiseFloorRef.current)) {
        noiseFloorRef.current = Math.min(0.03, noiseFloorRef.current * 0.98 + rms * 0.02);
      }
      if (isSpeechLevel(rms, noiseFloorRef.current)) {
        if (!speechStartedRef.current) speechStartedRef.current = now;
        if (lastSpeechRef.current) speechMsRef.current += Math.min(100, now - lastSpeechRef.current);
        lastSpeechRef.current = now;
        setListening(true);
        if (speakingRef.current && now - speechStartedRef.current > 280) {
          stopSpeaking();
          onInterruptRef.current?.();
          setMicNote("Interrupted — I'm listening.");
          restartRecorderSegment();
          return;
        }
      } else if (lastSpeechRef.current && now - lastSpeechRef.current > 350) {
        speechStartedRef.current = 0;
      }
      if (modeRef.current === "live" && !finishingSegmentRef.current && shouldFinishUtterance({
        speechMs: speechMsRef.current,
        silenceMs: lastSpeechRef.current ? now - lastSpeechRef.current : 0,
        segmentMs: now - segmentStartedRef.current,
      })) {
        void finishRecorderSegment(true);
        return;
      }
      vadFrameRef.current = requestAnimationFrame(tick);
    };
    vadFrameRef.current = requestAnimationFrame(tick);
  }

  function startRecorderSegment() {
    const stream = streamRef.current;
    if (!stream || !modeRef.current || intentionalStopRef.current) return;
    chunksRef.current = [];
    speechStartedRef.current = 0;
    lastSpeechRef.current = 0;
    speechMsRef.current = 0;
    segmentStartedRef.current = performance.now();
    finishingSegmentRef.current = false;
    const mime = preferredRecorderMime(type => {
      try { return MediaRecorder.isTypeSupported(type); } catch { return false; }
    });
    recorderMimeRef.current = mime;
    const recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    recorderRef.current = recorder;
    recorder.ondataavailable = event => { if (event.data.size) chunksRef.current.push(event.data); };
    recorder.onerror = () => setMicError("Recording failed. Tap Start live voice again.");
    recorder.start(250);
    setListening(true);
    monitorVad();
  }

  function restartRecorderSegment() {
    const recorder = recorderRef.current;
    recorderRef.current = null;
    if (recorder && recorder.state !== "inactive") {
      recorder.onstop = () => startRecorderSegment();
      try { recorder.stop(); return; } catch { /* restart below */ }
    }
    startRecorderSegment();
  }

  async function finishRecorderSegment(send: boolean) {
    const recorder = recorderRef.current;
    if (!recorder || finishingSegmentRef.current) return;
    finishingSegmentRef.current = true;
    stopVad();
    const mode = modeRef.current;
    const hadSpeech = speechMsRef.current >= 250 || mode === "dictation";
    const blob = await new Promise<Blob | null>(resolve => {
      recorder.onstop = () => resolve(chunksRef.current.length
        ? new Blob(chunksRef.current, { type: recorder.mimeType || recorderMimeRef.current || "audio/webm" }) : null);
      try { recorder.stop(); } catch { resolve(null); }
    });
    recorderRef.current = null;
    if (send && hadSpeech && blob && blob.size > 1200) {
      setTranscribing(true);
      setMicNote("Heard you — transcribing…");
      try {
        const text = await transcribeBlob(blob);
        if (text && !isEcho(text)) {
          setHeard(text);
          if (mode === "dictation") onDictationRef.current?.(text);
          onSendRef.current(text, mode === "live" ? "live" : "dictation");
          setMicNote(mode === "live" ? "● Live — listening, pause to send" : "");
        } else if (!text) {
          setMicNote("I didn't catch that. Say it again.");
        }
      } catch (error) {
        setMicError(error instanceof Error ? error.message : "Transcription failed. Try again.");
      } finally {
        setTranscribing(false);
      }
    }
    if (mode === "live" && modeRef.current === "live" && !intentionalStopRef.current) {
      startRecorderSegment();
    } else if (mode === "dictation" && send) {
      stopRecorderStream();
      modeRef.current = null;
      setDictating(false);
      setListening(false);
    }
  }

  function stopRecorderStream() {
    stopVad();
    const recorder = recorderRef.current;
    recorderRef.current = null;
    if (recorder && recorder.state !== "inactive") {
      recorder.onstop = null;
      try { recorder.stop(); } catch { /* already stopped */ }
    }
    streamRef.current?.getTracks().forEach(track => track.stop());
    streamRef.current = null;
    analyserRef.current = null;
    void audioContextRef.current?.close().catch(() => undefined);
    audioContextRef.current = null;
  }

  async function startRecorderMode(mode: "live" | "dictation"): Promise<boolean> {
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") return false;
    try {
      setMicNote("Allow microphone access to talk.");
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      if (intentionalStopRef.current || modeRef.current !== mode) {
        stream.getTracks().forEach(track => track.stop());
        return true;
      }
      streamRef.current = stream;
      const AudioCtor = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (AudioCtor) {
        const context = new AudioCtor();
        audioContextRef.current = context;
        const source = context.createMediaStreamSource(stream);
        const analyser = context.createAnalyser();
        analyser.fftSize = 2048;
        source.connect(analyser);
        analyserRef.current = analyser;
        await context.resume().catch(() => undefined);
      }
      setMicError("");
      setMicNote(mode === "live" ? "● Live — listening, pause to send" : "● Dictating — tap the mic to send");
      startRecorderSegment();
      return true;
    } catch (error) {
      const name = error instanceof DOMException ? error.name : "";
      if (name === "NotAllowedError" || name === "SecurityError") {
        setMicError("Microphone permission was denied. Allow microphone access for musk-ai.pages.dev in your browser/site settings, then tap Start live voice again.");
      } else if (name === "NotFoundError" || name === "OverconstrainedError") {
        setMicError("No microphone was found on this device.");
      } else {
        setMicError("The microphone could not start. Check browser permissions and tap Start live voice again.");
      }
      modeRef.current = null;
      setLive(false);
      setDictating(false);
      setListening(false);
      return true; // handled honestly; do not silently fall through
    }
  }

  function startRecognition() {
    const Constructor = speechRecognitionConstructor();
    if (!Constructor) {
      setUnsupported(true);
      setMicError("Live voice needs speech recognition, which this browser does not support (Chrome or Edge work best). Type your message instead — replies can still be spoken.");
      modeRef.current = null;
      setLive(false);
      setDictating(false);
      return;
    }
    setUnsupported(false);
    const instance = new Constructor();
    recognitionRef.current = instance;
    instance.lang = "en-US";
    instance.continuous = true;
    instance.interimResults = true;
    instance.onresult = event => {
      if (recognitionRef.current !== instance || intentionalStopRef.current) return;
      networkErrorsRef.current = 0;
      let interimText = "";
      for (let index = event.resultIndex; index < event.results.length; index++) {
        const item = event.results[index];
        const transcript = item[0]?.transcript || "";
        if (item.isFinal) {
          if (isEcho(transcript)) continue; // the AI hearing itself
          pendingFinalRef.current = `${pendingFinalRef.current} ${transcript}`.trim();
        } else {
          interimText += transcript;
        }
      }
      interimRef.current = isEcho(interimText) ? "" : interimText.trim();
      setHeard(pendingFinalRef.current);
      setInterim(interimRef.current);
      const spokenNow = `${pendingFinalRef.current} ${interimRef.current}`.trim();
      // Barge-in: the user talks over the reply -> stop TTS at once,
      // keep listening, and let the silence timer send their words.
      if (shouldBargeIn(spokenNow, spokenTextRef.current, speakingRef.current)) {
        stopSpeaking();
        onInterruptRef.current?.();
        setMicNote("Interrupted — I'm listening.");
      }
      if (modeRef.current === "dictation") {
        onDictationRef.current?.(spokenNow);
      }
      if (pendingFinalRef.current.length > 500) {
        if (silenceTimer.current) window.clearTimeout(silenceTimer.current);
        flushPending();
        return;
      }
      scheduleSilenceSend();
    };
    instance.onerror = event => {
      const fatal: Record<string, string> = {
        "not-allowed": "Microphone permission was denied. Allow microphone access in your browser settings, then start live voice again.",
        "service-not-allowed": "The browser's speech recognition service is not allowed here. Check browser permissions or type instead.",
        "audio-capture": "No microphone was found. Connect one, then start live voice again.",
      };
      if (fatal[event.error]) {
        setMicError(fatal[event.error]);
        stopAll(false);
        return;
      }
      if (event.error === "network") {
        networkErrorsRef.current += 1;
        if (networkErrorsRef.current >= 3) {
          setMicError("Speech recognition keeps hitting network problems, so live voice stopped. Check your connection and start it again.");
          stopAll(false);
        }
      }
      // "no-speech" / "aborted": onend auto-restarts while live.
    };
    instance.onend = () => {
      setListening(false);
      if (recognitionRef.current === instance) recognitionRef.current = null;
      if (intentionalStopRef.current) return;
      if (modeRef.current === "live") {
        // Chrome ends continuous sessions on its own: restart quietly.
        restartTimer.current = window.setTimeout(() => {
          restartTimer.current = null;
          if (modeRef.current === "live" && !intentionalStopRef.current) startRecognition();
        }, RESTART_DELAY_MS);
      } else if (modeRef.current === "dictation") {
        modeRef.current = null;
        setDictating(false);
        flushPending();
      }
    };
    try {
      instance.start();
      setListening(true);
    } catch {
      // Already running or a transient failure: retry once if live.
      if (modeRef.current === "live" && !intentionalStopRef.current) {
        restartTimer.current = window.setTimeout(() => {
          restartTimer.current = null;
          if (modeRef.current === "live") startRecognition();
        }, 600);
      } else {
        setMicError("The microphone could not start. Check browser permissions and try again.");
        modeRef.current = null;
        setLive(false);
        setDictating(false);
      }
    }
  }

  function stopAll(sendPending: boolean) {
    intentionalStopRef.current = true;
    clearTimers();
    stopRecorderStream();
    const recognition = recognitionRef.current;
    recognitionRef.current = null;
    modeRef.current = null;
    setLive(false);
    setDictating(false);
    setListening(false);
    if (!speakingRef.current) publishAudioLevel(0, true);
    try { recognition?.abort(); } catch { /* already stopped */ }
    if (sendPending) flushPending();
    else {
      pendingFinalRef.current = "";
      interimRef.current = "";
      setHeard("");
      setInterim("");
    }
  }

  function startLive() {
    if (modeRef.current === "live") return;
    if (modeRef.current) stopAll(false);
    unlockAudio();
    setMicError("");
    setMicNote("");
    networkErrorsRef.current = 0;
    intentionalStopRef.current = false;
    pendingFinalRef.current = "";
    interimRef.current = "";
    setHeard("");
    setInterim("");
    modeRef.current = "live";
    setLive(true);
    setDictating(false);
    void startRecorderMode("live").then(handled => {
      if (!handled && modeRef.current === "live") startRecognition();
    });
  }

  function stopLive() {
    stopSpeaking();
    stopAll(false);
    setMicNote("");
  }

  function startDictation() {
    if (modeRef.current === "dictation") return;
    if (modeRef.current) stopAll(false);
    unlockAudio();
    setMicError("");
    setMicNote("");
    intentionalStopRef.current = false;
    pendingFinalRef.current = "";
    interimRef.current = "";
    setHeard("");
    setInterim("");
    modeRef.current = "dictation";
    setDictating(true);
    void startRecorderMode("dictation").then(handled => {
      if (!handled && modeRef.current === "dictation") startRecognition();
    });
  }

  function stopDictation() {
    unlockAudio(); // Stop & send is a gesture: refresh activation
    if (modeRef.current !== "dictation") return;
    if (recorderRef.current) { void finishRecorderSegment(true); return; }
    // Send what was heard (final + any interim), then stop.
    stopAll(true);
  }

  useEffect(() => () => {
    intentionalStopRef.current = true;
    clearTimers();
    stopRecorderStream();
    try { recognitionRef.current?.abort(); } catch { /* noop */ }
    if (playbackFrameRef.current) cancelAnimationFrame(playbackFrameRef.current);
    playbackFrameRef.current = null;
    try { playbackSourceRef.current?.disconnect(); } catch { /* noop */ }
    try { playbackAnalyserRef.current?.disconnect(); } catch { /* noop */ }
    void playbackContextRef.current?.close().catch(() => undefined);
    try { bufferSourceRef.current?.stop(); } catch { /* noop */ }
    audioRef.current?.pause();
    try { window.speechSynthesis?.cancel(); } catch { /* noop */ }
  }, []);

  return {
    live, listening, dictating, speaking, transcribing, audioLevel, heard, interim, unsupported,
    micError, micNote, startLive, stopLive, startDictation, stopDictation,
    unlockAudio, playReply, speakBrowser, browserSpeechAvailable,
    stopSpeaking,
    clearMicMessages: () => { setMicError(""); setMicNote(""); },
  };
}
