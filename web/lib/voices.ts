export type VoiceOption = { id: string; name: string; gender: "Female" | "Male"; description: string; isDefault?: boolean };

// Named Voice Chat voices. Only one Fish Audio reference ID is configured on
// the server (FISH_REFERENCE_ID); the default voice uses it. The other voices
// are honest placeholders until a real Fish reference ID is saved for them in
// Settings (stored in this browser's localStorage) — no IDs are invented here.
export const VOICE_OPTIONS: VoiceOption[] = [
  { id: "aria", name: "Aria", gender: "Female", description: "Warm and natural", isDefault: true },
  { id: "nova", name: "Nova", gender: "Female", description: "Bright and clear" },
  { id: "marcus", name: "Marcus", gender: "Male", description: "Deep and steady" },
  { id: "leo", name: "Leo", gender: "Male", description: "Friendly and relaxed" },
];

const SELECTED_KEY = "pa_voice_id";
const REFS_KEY = "pa_voice_reference_ids";

export function loadSelectedVoice(): string {
  if (typeof window === "undefined") return VOICE_OPTIONS[0].id;
  const saved = localStorage.getItem(SELECTED_KEY);
  return VOICE_OPTIONS.some(voice => voice.id === saved) ? (saved as string) : VOICE_OPTIONS[0].id;
}

export function saveSelectedVoice(id: string) {
  if (typeof window !== "undefined") localStorage.setItem(SELECTED_KEY, id);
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
  return loadVoiceReferenceIds()[voiceId] || undefined;
}

export function voiceById(voiceId: string): VoiceOption {
  return VOICE_OPTIONS.find(voice => voice.id === voiceId) || VOICE_OPTIONS[0];
}

export function voiceStatusNote(voiceId: string): string {
  const voice = voiceById(voiceId);
  if (referenceIdFor(voiceId)) return `${voice.name} uses the Fish reference ID saved in Settings.`;
  if (voice.isDefault) return `${voice.name} is the configured default voice.`;
  return `${voice.name} needs a Fish reference ID — add one in Settings → Voice Chat voices. Until then, replies use the configured default voice.`;
}
