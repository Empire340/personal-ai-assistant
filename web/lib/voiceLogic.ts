/** Pure live-voice decisions, unit-tested in tests/voice-logic.test.mjs. */
export const SILENCE_AFTER_FINAL_MS = 1400;
export const SILENCE_AFTER_INTERIM_MS = 2600;

export function normalizeSpeech(text: string): string {
  return text.toLowerCase().replace(/[^a-z0-9\s]/g, " ").replace(/\s+/g, " ").trim();
}
/** True when the mic is only hearing the AI's own reply being spoken. */
export function isEcho(heard: string, spoken: string, speaking: boolean): boolean {
  const heardText = normalizeSpeech(heard);
  const spokenText = normalizeSpeech(spoken);
  return Boolean(speaking && spokenText && heardText.length >= 3 && spokenText.includes(heardText));
}
/** User talks over the reply with real (non-echo) words -> cut TTS. */
export function shouldBargeIn(heard: string, spoken: string, speaking: boolean): boolean {
  return speaking && heard.trim().length >= 3 && !isEcho(heard, spoken, speaking);
}
/** Pause-to-send delay, or null when there is nothing to send yet. */
export function silenceDelayMs(hasFinal: boolean, hasInterim: boolean): number | null {
  if (hasFinal) return SILENCE_AFTER_FINAL_MS;
  if (hasInterim) return SILENCE_AFTER_INTERIM_MS;
  return null;
}
/** Clear fallback wording for a preset voice with no Fish reference yet. */
export function presetFallbackNote(name: string): string {
  return `${name} is not added yet, so replies use Elon Musk until you search for or clone a voice.`;
}

/** Recorder VAD: RMS level is speech above an adaptive floor. */
export function isSpeechLevel(rms: number, noiseFloor: number): boolean {
  return rms > Math.max(0.018, noiseFloor * 2.4);
}
export function shouldFinishUtterance(input: {
  speechMs: number; silenceMs: number; segmentMs: number;
}): boolean {
  if (input.segmentMs >= 30_000) return input.speechMs >= 250;
  return input.speechMs >= 300 && input.silenceMs >= 1150;
}
export function preferredRecorderMime(isSupported: (mime: string) => boolean): string {
  return ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus", "audio/webm"]
    .find(isSupported) || "";
}

/** Split streamed reply text into speakable sentences as soon as each
 *  one completes, so live-voice TTS starts while the model is still
 *  writing. Decimals (25.81%) and short fragments never split early;
 *  very long clauses split at a comma/semicolon so speech is not held
 *  hostage by one huge sentence. `final` flushes the remainder. */
export function extractSentences(
  buffer: string, final = false,
): { sentences: string[]; rest: string } {
  const sentences: string[] = [];
  let rest = buffer;
  for (;;) {
    const match = rest.match(/^([\s\S]*?[.!?])(\s+)(?=[A-Z0-9"“'(])/);
    if (match && match[1].trim().length >= 12) {
      sentences.push(match[1].trim());
      rest = rest.slice(match[0].length);
      continue;
    }
    if (rest.length > 220) {
      const cut = Math.max(rest.lastIndexOf(", ", 220),
        rest.lastIndexOf("; ", 220), rest.lastIndexOf(": ", 220));
      if (cut > 80) {
        sentences.push(rest.slice(0, cut + 1).trim());
        rest = rest.slice(cut + 2);
        continue;
      }
    }
    break;
  }
  if (final && rest.trim()) {
    sentences.push(rest.trim());
    rest = "";
  }
  return { sentences, rest };
}

/** Deterministic app actions the chat executes itself, so voice
 *  control works even if the model's wording is imperfect. */
export type VoiceAction = "voice-on" | "voice-off" | "end-live";
export function detectVoiceAction(text: string): VoiceAction | null {
  const t = ` ${normalizeSpeech(text)} `;
  if (/\b(end|stop|turn off|switch off|close) (the )?(live|listening)\b/.test(t)
    || /\bstop listening\b/.test(t)) return "end-live";
  if (/\b(turn|switch) (the )?voice off\b/.test(t)
    || /\bvoice (replies? )?(off|disabled)\b/.test(t)
    || /\bstop speaking\b/.test(t)
    || /\btext only\b/.test(t)
    || /\b(don t|do not|never) speak\b/.test(t)
    || /\bmute (your )?(voice|replies)\b/.test(t)) return "voice-off";
  if (/\b(turn|switch) (the )?voice on\b/.test(t)
    || /\bvoice (replies? )?(on|enabled)\b/.test(t)
    || /\b(respond|reply|answer|talk|speak)( back)? (to me )?(in|with|using) (your )?voice\b/.test(t)
    || /\bspeak to me\b/.test(t)
    || /\bcan you (respond|reply|answer|speak|talk)( back)?( to me)? in voice\b/.test(t)
    || /\buse (your )?voice\b/.test(t)
    || /\bi (can t|cannot) hear (you|anything)\b/.test(t)) return "voice-on";
  return null;
}
/** True when the message is only the command (no extra question),
 *  so the app answers with its own confirmation instead of the model. */
export function isPureVoiceCommand(text: string): boolean {
  return normalizeSpeech(text).split(" ").filter(Boolean).length <= 9
    && detectVoiceAction(text) !== null;
}
/** Live TTS (server: Gemini primary, Aura/Groq alongside, Fish
 *  staggered by a short grace) gets this long before browser
 *  speech may take over. 12s caps silence when the browser has
 *  no voices either; a later-sentence failure retries the server
 *  once instead of falling to voiceless browser speech. */
export const LIVE_TTS_FIRST_SENTENCE_WAIT_MS = 6000;
export const LIVE_TTS_SENTENCE_WAIT_MS = 8000;
export const LIVE_TTS_NO_BROWSER_WAIT_MS = 12_000;
// Back-compat aliases (older imports/tests).
export const FISH_FIRST_SENTENCE_WAIT_MS = LIVE_TTS_FIRST_SENTENCE_WAIT_MS;
export const FISH_SENTENCE_WAIT_MS = LIVE_TTS_SENTENCE_WAIT_MS;
export const FISH_FIRST_SENTENCE_NO_BROWSER_WAIT_MS = LIVE_TTS_NO_BROWSER_WAIT_MS;
export const FISH_SENTENCE_NO_BROWSER_WAIT_MS = LIVE_TTS_NO_BROWSER_WAIT_MS;

export function liveTtsWaitMs(
  firstSentence: boolean, browserSpeechAvailable: boolean,
): number {
  if (browserSpeechAvailable) {
    return firstSentence
      ? LIVE_TTS_FIRST_SENTENCE_WAIT_MS : LIVE_TTS_SENTENCE_WAIT_MS;
  }
  return LIVE_TTS_NO_BROWSER_WAIT_MS;
}
export const fishWaitMs = liveTtsWaitMs;

/** Voice Studio generation deadline, scaled by message length.
 *
 * Jan 2 live evidence: a 1,008-char message expanded by Tags to
 * 1,644 chars streamed its preview fine, then the fixed 120s client
 * deadline killed it ("Voice streaming took too long.") before the
 * rest finished — long notes generate whole text now, but Fish free
 * queueing + several chunk calls (bounded parallelism server-side,
 * per-chunk timeouts up to 180s for large chunks) cannot fit 120s.
 *
 * Short notes keep the proven 120s. Longer notes get +60s per
 * ~500 effective chars over 400, capped at 10 minutes. Effective
 * length inflates the editor text for server-side expansion:
 * calm pace adds direction + distributed pauses (~+20%), other
 * paces add anchoring/direction (~+5-10%). The tagged length in
 * the editor is what counts, not the pre-tag message. */
export function voiceGenerationDeadlineMs(
  textLength: number, pace = 0,
): number {
  const factor = pace < 0 ? 1.2 : pace > 0 ? 1.05 : 1.1;
  const effective = Math.ceil(Math.max(0, textLength) * factor);
  if (effective <= 400) return 120_000;
  return Math.min(
    600_000,
    120_000 + Math.ceil((effective - 400) / 500) * 60_000,
  );
}
