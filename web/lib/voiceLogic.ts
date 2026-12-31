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
