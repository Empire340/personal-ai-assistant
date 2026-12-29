import { API_URL, api } from "@/lib/api";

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
  voice?: VoiceSearchResult;
};

// Named Voice Chat voices. Only one Fish Audio reference ID is configured on
// the server (FISH_REFERENCE_ID); the default voice uses it. The other preset
// voices are honest placeholders until a real Fish reference ID is saved for
// them in Settings, or a searched/cloned voice is selected below.
export const VOICE_OPTIONS: VoiceOption[] = [
  { id: "aria", name: "Aria", gender: "Female", description: "Warm and natural", isDefault: true },
  { id: "nova", name: "Nova", gender: "Female", description: "Bright and clear" },
  { id: "marcus", name: "Marcus", gender: "Male", description: "Deep and steady" },
  { id: "leo", name: "Leo", gender: "Male", description: "Friendly and relaxed" },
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

export function voiceStatusNote(voiceId: string): string {
  if (voiceId.startsWith(CUSTOM_PREFIX)) {
    const referenceId = referenceIdFor(voiceId);
    const custom = loadCustomVoices().find(voice => voice.referenceId === referenceId);
    const name = custom?.name || "Selected voice";
    if (custom?.state && custom.state !== "trained") {
      return `${name} is saved, but Fish reports its state as "${custom.state}" — it may not speak until training finishes.`;
    }
    return `${name} is selected (Fish reference saved in this browser).`;
  }
  const voice = voiceById(voiceId);
  if (referenceIdFor(voiceId)) return `${voice.name} uses the Fish reference ID saved in Settings.`;
  if (voice.isDefault) return `${voice.name} is the configured default voice.`;
  return `${voice.name} needs a Fish reference ID — search or clone a voice below, or add an ID in Settings → Voice Chat voices. Until then, replies use the configured default voice.`;
}

/** GET /voices/search?q= — Fish public Voice Library via our API.
 *  Throws with the server's honest error detail on failure. */
export async function searchVoices(query: string, token: string): Promise<VoiceSearchResult[]> {
  const result = await api<{ voices?: VoiceSearchResult[] }>(
    `/voices/search?q=${encodeURIComponent(query.trim())}&page_size=20`,
    { timeoutMs: 45_000 }, token);
  return Array.isArray(result.voices) ? result.voices : [];
}

/** POST /voices/clone (multipart). Uses fetch directly because the
 *  shared api() helper forces a JSON content type; FormData must set
 *  its own multipart boundary. Owner-only on the server. */
export async function cloneVoice(
  input: { name: string; file: File; consent: boolean; transcript?: string },
  token: string,
): Promise<VoiceCloneResult> {
  const form = new FormData();
  form.append("name", input.name.trim());
  form.append("consent", input.consent ? "true" : "false");
  if (input.transcript?.trim()) form.append("transcript", input.transcript.trim());
  form.append("audio", input.file, input.file.name);
  let response: Response;
  try {
    response = await fetch(`${API_URL}/voices/clone`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: form,
      cache: "no-store",
      signal: AbortSignal.timeout(150_000),
    });
  } catch {
    throw new Error("Could not reach the Personal AI service to clone the voice. Check the API URL and try again.");
  }
  const data = await response.json().catch(() => ({})) as {
    detail?: unknown;
  } & Partial<VoiceCloneResult>;
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" && data.detail
      ? `${data.detail} (HTTP ${response.status})`
      : `Voice clone failed (${response.status}).`);
  }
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
/* element used for replies, and a blocked play is reported, with     */
/* Replay still available.                                            */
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

const SILENCE_AFTER_FINAL_MS = 1400;
const SILENCE_AFTER_INTERIM_MS = 2600;
const RESTART_DELAY_MS = 300;

function normalizeSpeech(text: string): string {
  return text.toLowerCase().replace(/[^a-z0-9\s]/g, " ").replace(/\s+/g, " ").trim();
}

export type LiveVoice = {
  live: boolean;
  listening: boolean;
  dictating: boolean;
  speaking: boolean;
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
  /** Auto-play a reply immediately (reuses the tap-unlocked element). */
  playReply: (url: string, spokenText?: string) => void;
  /** Barge-in: stop TTS now, keep listening if live. */
  stopSpeaking: () => void;
  clearMicMessages: () => void;
};

export function useLiveVoice(options: {
  /** Called with each finished utterance (live silence-send, dictation). */
  onSend: (text: string) => void;
  /** Dictation live text updates (before it is sent). */
  onDictation?: (text: string) => void;
}): LiveVoice {
  const [live, setLive] = useState(false);
  const [listening, setListening] = useState(false);
  const [dictating, setDictating] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [heard, setHeard] = useState("");
  const [interim, setInterim] = useState("");
  const [unsupported, setUnsupported] = useState(false);
  const [micError, setMicError] = useState("");
  const [micNote, setMicNote] = useState("");

  const onSendRef = useRef(options.onSend);
  onSendRef.current = options.onSend;
  const onDictationRef = useRef(options.onDictation);
  onDictationRef.current = options.onDictation;

  const modeRef = useRef<"live" | "dictation" | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const pendingFinalRef = useRef("");
  const interimRef = useRef("");
  const silenceTimer = useRef<number | null>(null);
  const restartTimer = useRef<number | null>(null);
  const intentionalStopRef = useRef(false);
  const networkErrorsRef = useRef(0);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const speakingRef = useRef(false);
  const spokenTextRef = useRef("");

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

  function stopSpeaking() {
    const player = audioRef.current;
    if (player && !player.paused) player.pause();
    spokenTextRef.current = "";
    setSpeakingBoth(false);
  }

  /** Create/unlock the reply audio element inside the user's tap so
   *  later auto-play is not blocked as unsolicited autoplay. */
  function unlockAudio() {
    if (!audioRef.current) audioRef.current = new Audio();
    const player = audioRef.current;
    player.muted = true;
    player.src = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=";
    player.play().then(() => { player.pause(); player.muted = false; })
      .catch(() => { player.muted = false; });
  }

  function playReply(url: string, spokenText = "") {
    if (!audioRef.current) audioRef.current = new Audio();
    const player = audioRef.current;
    player.pause();
    player.muted = false;
    player.src = url;
    spokenTextRef.current = normalizeSpeech(spokenText);
    player.onplay = () => setSpeakingBoth(true);
    player.onended = () => { spokenTextRef.current = ""; setSpeakingBoth(false); };
    player.onpause = () => setSpeakingBoth(false);
    player.play().catch(() => {
      setSpeakingBoth(false);
      setMicNote("The browser blocked auto-play of the voice reply. Tap Replay voice to hear it.");
    });
  }

  function flushPending() {
    const text = (pendingFinalRef.current || interimRef.current).trim();
    pendingFinalRef.current = "";
    interimRef.current = "";
    setHeard("");
    setInterim("");
    if (text) onSendRef.current(text);
    return text;
  }

  function scheduleSilenceSend() {
    if (silenceTimer.current) window.clearTimeout(silenceTimer.current);
    if (modeRef.current !== "live") return;
    const hasFinal = Boolean(pendingFinalRef.current.trim());
    const hasInterim = Boolean(interimRef.current.trim());
    if (!hasFinal && !hasInterim) return;
    silenceTimer.current = window.setTimeout(() => {
      silenceTimer.current = null;
      if (modeRef.current === "live") flushPending();
    }, hasFinal ? SILENCE_AFTER_FINAL_MS : SILENCE_AFTER_INTERIM_MS);
  }

  function isEcho(text: string): boolean {
    const heardText = normalizeSpeech(text);
    const spoken = spokenTextRef.current;
    return Boolean(speakingRef.current && spoken && heardText.length >= 3
      && spoken.includes(heardText));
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
      if (speakingRef.current && spokenNow.length >= 3 && !isEcho(spokenNow)) {
        stopSpeaking();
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
    const recognition = recognitionRef.current;
    recognitionRef.current = null;
    modeRef.current = null;
    setLive(false);
    setDictating(false);
    setListening(false);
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
    startRecognition();
  }

  function stopLive() {
    stopSpeaking();
    stopAll(false);
    setMicNote("Live voice off. Tap Start live voice to talk again, or use dictation/type.");
  }

  function startDictation() {
    if (modeRef.current) return;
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
    startRecognition();
  }

  function stopDictation() {
    if (modeRef.current !== "dictation") return;
    // Send what was heard (final + any interim), then stop.
    stopAll(true);
  }

  useEffect(() => () => {
    intentionalStopRef.current = true;
    clearTimers();
    try { recognitionRef.current?.abort(); } catch { /* noop */ }
    audioRef.current?.pause();
  }, []);

  return {
    live, listening, dictating, speaking, heard, interim, unsupported,
    micError, micNote, startLive, stopLive, startDictation, stopDictation,
    playReply, stopSpeaking,
    clearMicMessages: () => { setMicError(""); setMicNote(""); },
  };
}
