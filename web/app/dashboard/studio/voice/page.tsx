"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { api, API_URL, ApiError, freshToken, isAbortError, savedToken } from "@/lib/api";
import VoicePicker from "@/components/VoicePicker";
import UploadProgress from "@/components/UploadProgress";
import { apiUpload } from "@/lib/upload";
import type { UploadState } from "@/lib/uploadLogic";
import { loadSelectedVoice, referenceIdFor, saveSelectedVoice } from "@/lib/voices";
import { voiceGenerationDeadlineMs } from "@/lib/voiceLogic";
import styles from "./page.module.css";

/** Fish Audio bracket tags, grouped for the Tags dropdown. Tap a tag to
 *  drop it into the message where the voice should do it. */
const tagGroups: { label: string; tags: string[] }[] = [
  { label: "Sounds", tags: ["cough", "laughing", "chuckling", "giggling", "sighing", "gasping", "yawning", "humming", "crying", "sobbing", "sniffling", "clearing throat", "sneezing", "hiccup", "gulping", "panting", "groaning", "moaning", "whistling", "clicking tongue", "smacking lips", "deep breath", "exhaling"] },
  { label: "Feelings", tags: ["happy", "smiling", "excited", "joyful", "cheerful", "calm", "relaxed", "sad", "angry", "annoyed", "frustrated", "serious", "surprised", "shocked", "confident", "curious", "nervous", "anxious", "embarrassed", "shy", "playful", "proud", "relieved", "grateful", "loving", "romantic", "jealous", "bored", "tired", "sleepy", "confused", "determined", "hopeful", "disappointed", "scared", "amused", "sarcastic"] },
  { label: "Delivery", tags: ["soft", "whispering", "gentle", "warm", "tender", "shouting", "yelling", "breathless", "slowly", "quickly", "pausing", "singing", "rapping", "storytelling", "announcer voice", "dramatic", "mysterious", "seductive", "commanding", "pleading", "teasing", "joking", "deadpan", "energetic", "soothing", "intense", "quietly", "loudly", "hesitating", "stuttering", "trailing off", "pause", "short pause", "long pause", "long break"] },
];
const tagCount = tagGroups.reduce((total, group) => total + group.tags.length, 0);
type AudioFormat = "mp3" | "ogg" | "m4a";
type VoiceResponse = {
  audio_base64?: string | null;
  format?: string | null;
  formats?: Partial<Record<AudioFormat | "opus", string | null>> | null;
  missing_formats?: string[] | null;
  /** Preview responses: fetch pending formats from GET /voice/formats/{voice_id}. */
  voice_id?: string | null;
  pending_formats?: string[] | null;
};
/** A generated voice note plus the exact inputs that produced it, so lazy
 *  format requests and captions still match after the editor text changes. */
/** Voice adjustments that really change the note on Fish s3-pro-free
 *  (docs checked 2026-12-30): latency quality, MP3 bitrate/sample rate,
 *  text normalization + language are Fish parameters; volume is ours
 *  (Fish prosody speed/volume accept only defaults on the free tier,
 *  and temperature/top_p don't change s3-pro audio, so they are not
 *  offered). Defaults = the previous good sound. */
type VoiceAdjustments = { volume_db: number; latency: "balanced" | "normal"; mp3_bitrate: 64 | 128 | 192; sample_rate: 32000 | 44100; normalize: boolean; language: string };
const defaultAdjustments: VoiceAdjustments = { volume_db: 0, latency: "balanced", mp3_bitrate: 64, sample_rate: 44100, normalize: true, language: "" };
/** Premium blended lists in every theme: noticeable theme-aware panels,
 *  bold Open/Close pills — no little arrows, no plain lists, no rings. */
const listPanel = (open: boolean): React.CSSProperties => ({ marginTop: 12, border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 24, background: open ? "linear-gradient(145deg,var(--theme-soft,#fff1ea),var(--theme-surface,#fffdfb) 55%,var(--theme-bg3,#f6eefc))" : "linear-gradient(145deg,var(--theme-surface2,#fbf3f0),var(--theme-surface,#fffdfb) 55%,var(--theme-bg3,#f6eefc))", boxShadow: "0 14px 36px var(--theme-shadow,rgba(90,30,20,.14))", overflow: "hidden", color: "var(--theme-text,#2a1a16)" });
const listHeader: React.CSSProperties = { width: "100%", minHeight: 82, display: "flex", alignItems: "center", gap: 12, padding: "16px 18px", border: 0, background: "transparent", color: "var(--theme-text,#2a1a16)", cursor: "pointer", textAlign: "left", fontFamily: "inherit" };
const listTitle: React.CSSProperties = { display: "block", fontFamily: 'Georgia,"Times New Roman",serif', fontSize: 21, fontWeight: 800, lineHeight: 1.2 };
const listSub: React.CSSProperties = { display: "block", marginTop: 3, fontSize: 13.5, fontWeight: 700, lineHeight: 1.45, color: "var(--theme-accent,#e10600)" };
const togglePill: React.CSSProperties = { marginLeft: "auto", flex: "0 0 auto", borderRadius: 999, padding: "9px 15px", background: "linear-gradient(135deg,var(--theme-accent,#e10600),var(--theme-accent2,#ff7a66))", color: "var(--theme-on-accent,#fff)", fontSize: 13, fontWeight: 800, boxShadow: "0 7px 18px var(--theme-shadow,rgba(90,30,20,.14))" };
const selectedPill: React.CSSProperties = { marginLeft: "auto", flex: "0 0 auto", borderRadius: 999, padding: "7px 12px", background: "linear-gradient(135deg,var(--theme-accent,#e10600),var(--theme-accent2,#ff7a66))", color: "var(--theme-on-accent,#fff)", fontSize: 12, fontWeight: 800 };
const optionRow = (selected: boolean): React.CSSProperties => ({ width: "100%", minHeight: 56, display: "flex", alignItems: "center", gap: 12, padding: "11px 14px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 18, background: selected ? "linear-gradient(135deg,var(--theme-soft,#fff1ea),var(--theme-bg3,#f6eefc))" : "linear-gradient(135deg,var(--theme-surface,#fffdfb),var(--theme-surface2,#fbf3f0))", boxShadow: "0 8px 22px var(--theme-shadow,rgba(90,30,20,.10))", color: "var(--theme-text,#2a1a16)", cursor: "pointer", textAlign: "left", fontFamily: "inherit", fontSize: 15, fontWeight: selected ? 800 : 650, lineHeight: 1.4 });
const presetPill = (selected: boolean): React.CSSProperties => ({ minHeight: 44, padding: "9px 16px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 999, background: selected ? "linear-gradient(135deg,var(--theme-accent,#e10600),var(--theme-accent2,#ff7a66))" : "linear-gradient(135deg,var(--theme-surface,#fffdfb),var(--theme-surface2,#fbf3f0))", color: selected ? "var(--theme-on-accent,#fff)" : "var(--theme-text,#2a1a16)", fontWeight: 800, fontSize: 14, cursor: "pointer", boxShadow: "0 6px 16px var(--theme-shadow,rgba(90,30,20,.10))" });
const backPill: React.CSSProperties = { display: "inline-flex", alignItems: "center", minHeight: 48, padding: "10px 18px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 999, background: "linear-gradient(135deg,var(--theme-surface,#fffdfb),var(--theme-soft,#fff1ea))", color: "var(--theme-accent,#e10600)", fontWeight: 800, fontSize: 15, textDecoration: "none", boxShadow: "0 8px 20px var(--theme-shadow,rgba(90,30,20,.12))" };
function OptionList<T extends string | number>({ label, value, options, onPick, columns = 1 }: { label: string; value: T; options: { value: T; label: string }[]; onPick: (value: T) => void; columns?: number }) {
  return <div>
    <span className="studio-field-label" style={{ display: "block", color: "var(--theme-muted,#6f5a54)" }}>{label}</span>
    <div role="radiogroup" aria-label={label} style={{ display: "grid", gridTemplateColumns: columns > 1 ? `repeat(${columns},minmax(0,1fr))` : undefined, gap: 10, marginTop: 8 }}>
      {options.map(option => <button key={String(option.value)} type="button" role="radio" aria-checked={value === option.value}
        style={optionRow(value === option.value)} onClick={() => onPick(option.value)}>
        <span style={{ minWidth: 0 }}>{option.label}</span>
        {value === option.value && <span style={selectedPill}>Selected</span>}
      </button>)}
    </div>
  </div>;
}
type VoiceSnapshot = { text: string; referenceId: string; pace: number; adjustments: VoiceAdjustments };
type VoiceResult = VoiceSnapshot & { voiceId?: string; formats: Partial<Record<AudioFormat, string>> };
/** Safari reports a dropped fetch as "Load failed" — never show that raw. */
function friendlyVoiceError(caught: unknown): string {
  const message = caught instanceof Error ? caught.message : "";
  if (/load failed|failed to fetch|network|connection/i.test(message)) return "The connection dropped while generating. Tap Try again.";
  return message || "Voice generation failed. Tap Try again.";
}
/** Completeness marker the API appends after the final audio byte of
 *  /voice/preview-stream. A stream ending without it is incomplete
 *  (dropped/aborted generation) and must surface as an error — never
 *  as a ready preview/download cut off mid-message (Jan 2 bug). */
const VOICE_STREAM_END_MARKER = new TextEncoder().encode("\0MUSK-AI-VOICE-COMPLETE\0");
type ShareTarget = "WhatsApp" | "Telegram" | "Signal" | "Discord";
type ShareSpec = { format: "ogg" | "m4a"; filename: string; mime: string; title: string; url?: string };
/** Every generated voice note file is named exactly "voice message"
 *  plus its format extension, in every app, download and send. */
const voiceMessageFilename = { opus: "voice message.opus", ogg: "voice message.ogg", m4a: "voice message.m4a", mp3: "voice message.mp3" } as const;
const shareSpecs: Record<ShareTarget, ShareSpec> = {
  WhatsApp: { format: "ogg", filename: voiceMessageFilename.opus, mime: "audio/ogg", title: "Voice message for WhatsApp", url: "https://wa.me/" },
  Telegram: { format: "ogg", filename: voiceMessageFilename.ogg, mime: "audio/ogg", title: "Voice message for Telegram", url: "https://t.me/" },
  Signal: { format: "m4a", filename: voiceMessageFilename.m4a, mime: "audio/mp4", title: "Voice message for Signal" },
  Discord: { format: "ogg", filename: voiceMessageFilename.ogg, mime: "audio/ogg", title: "Voice message for Discord", url: "https://discord.com/channels/@me" },
};
const mimeFor: Record<AudioFormat, string> = { mp3: "audio/mpeg", ogg: "audio/ogg", m4a: "audio/mp4" };
/** Discord direct send: channel ID only — the bot token stays on
 *  the server (DISCORD_BOT_TOKEN), never in this page. The test
 *  channel is the default; Musk's last channel is remembered in
 *  this browser only. */
const discordDefaultChannelId = "1473474881285787917";
const discordChannelStorageKey = "musk-ai-discord-channel-id";

/** Instant local emotion tags, mirroring the backend director: one
 *  very steady realistic tone matched to the wording, same voice and
 *  tuning throughout. Every tag the user placed stays where it is —
 *  pause/break/sigh/laugh/chuckle cues soften to the tuning and the
 *  voice returns to it right after; feelings/delivery tags carry a
 *  same-steady-voice qualifier. Used if /voice/tags is slow or
 *  fails, so Add Emotion Tags never hangs on the free model queue. */
const steadyCues: Record<string, string> = { pause: "pause", pausing: "short pause", "short pause": "short pause", "quick pause": "short pause", "long pause": "long pause", break: "pause", "short break": "short pause", "long break": "long pause", sigh: "soft sigh", sighs: "soft sigh", sighing: "soft sigh", laugh: "soft laugh", laughs: "soft laugh", laughing: "soft laugh", chuckle: "soft chuckle", chuckles: "soft chuckle", chuckling: "soft chuckle", giggling: "soft giggle", gasping: "soft gasp", "deep breath": "deep breath", exhaling: "soft exhale", cough: "soft cough", humming: "soft humming", crying: "soft crying", sobbing: "soft sobbing", sniffling: "soft sniffling", yawning: "soft yawn", groaning: "soft groan", hesitating: "hesitating", "trailing off": "trailing off" };
function anchorSteadyTags(value: string) {
  if (!/\[[^\]]+\]/.test(value)) return value;
  let seenTag = false;
  const anchored = value.replace(/\[([^\]]+)\](\s*)/g, (whole, raw: string, after: string, offset: number) => {
    const content = raw.trim(); const key = content.toLowerCase().replace(/\s+/g, " ");
    const cue = steadyCues[key] || (Object.values(steadyCues).includes(key) ? key : "");
    const leading = !seenTag && !value.slice(0, offset).replace(/\[[^\]]+\]/g, "").trim();
    seenTag = true;
    if (cue) {
      const rest = value.slice(offset + whole.length);
      const spokenAfter = rest.replace(/\[[^\]]+\]/g, "").trim();
      return `[${cue}]${spokenAfter && !rest.trimStart().startsWith("[") ? " [same steady natural voice]" : ""}${after || " "}`;
    }
    if (leading || /steady/i.test(content)) return whole;
    return `[${content}, in the same steady natural voice]${after || " "}`;
  }).replace(/[ \t]{2,}/g, " ").trim();
  const first = anchored.match(/^\[([^\]]+)\]/);
  if (first && !steadyCues[first[1].trim().toLowerCase()]) {
    return /steady/i.test(first[1]) ? anchored : anchored.replace(first[0], `[${first[1].trim()}, steady and natural, same voice and tuning throughout]`);
  }
  return anchored.toLowerCase().startsWith("[steady and natural") ? anchored : `[steady and natural, same voice and tuning throughout] ${anchored}`;
}

/** Natural commas/stops + distributed cues, mirroring backend director:
 *  punctuation only where a speaker breathes/stops, tags at exact clause
 *  boundaries throughout (never clustered), wording untouched. */
function clauseWords(value: string) { return (value.match(/[A-Za-z0-9'’]+/g) || []).length; }
function enhancePunctuation(value: string) {
  if (!value.trim()) return value;
  let sentenceStart = true;
  const parts = value.split(/(\[[^\]]+\])/).map(part => {
    if (part.startsWith("[") || !part.trim()) return part;
    let text = part;
    if (sentenceStart) {
      text = text.replace(/^(\s*(?:well|actually|honestly|listen|look|so|now|please))(?=\s+(?:I\b|[A-Z]))/i, "$1,");
      text = text.replace(/^(\s*(?:if|when|because|although|while)\b[^,.!?;]{8,}?)\s+(?=(?:I|you|he|she|we|they|it)\b)/i, "$1, ");
    }
    text = text.replace(/(?<=[A-Za-z0-9])\s+(however|therefore|instead|meanwhile)\s+(?=[A-Za-z])/gi, ", $1, ");
    const conj = (_m: string, before: string, word: string, after: string) =>
      clauseWords(before) >= 4 && clauseWords(after) >= 3 ? `${before}, ${word} ${after}` : _m;
    text = text.replace(/([A-Za-z0-9'’ ]+?)\s+(but|so|yet|because|although|though)\s+([A-Za-z0-9'’ ]+?)(?=$|[.!?;])/gi, conj);
    text = text.replace(/([A-Za-z0-9'’ ]+?)\s+(and|or)\s+((?:I|you|he|she|we|they|it)\b[A-Za-z0-9'’ ]+?)(?=$|[.!?;])/gi, conj);
    sentenceStart = /[.!?]\s*$/.test(text);
    return text;
  });
  let result = parts.join("");
  const spoken = value.replace(/\[[^\]]+\]/g, " ");
  if (clauseWords(spoken) >= 34 && !/\[(?:short |long )?(?:pause|break)\]/i.test(result)) {
    result = result.replace(/,\s+(but|because|so)\s+/i, ", [short pause] $1 ");
  }
  if (!/[.!?…]["')\]]*\s*(?:\[[^\]]+\]\s*)*$/.test(result)) {
    const plain = result.replace(/\[[^\]]+\]/g, " ").trim();
    const mark = /^(?:who|what|when|where|why|how|do|does|did|can|could|would|will|are|is|was|were|have|has|should)\b/i.test(plain) ? "?" : ".";
    result = result.replace(/([A-Za-z0-9])(\s*(?:\[[^\]]+\]\s*)*)$/, `$1${mark}$2`);
  }
  return result.replace(/[ \t]{2,}/g, " ").trim();
}
function distributeTags(value: string) {
  const total = clauseWords(value.replace(/\[[^\]]+\]/g, " "));
  if (total < 14) return value;
  const candidates: Array<[number, number, string]> = [];
  for (const m of value.matchAll(/,\s+(?=(?:but|yet|however|because|so)\b)/gi)) candidates.push([0, m.index + m[0].length, "[short pause]"]);
  for (const m of value.matchAll(/[.!?]\s+(?=[A-Z])/g)) candidates.push([2, m.index + m[0].length, "[pause]"]);
  for (const [words, tag] of [[/sorry|sad|miss|hurt|lost|tired|frustration|difficult|circles/i, "[soft sigh]"], [/funny|laugh|joke|hilarious/i, "[soft chuckle]"], [/wow|amazing|wonderful|great news|wish you well|happiness and peace/i, "[warmly]"]] as const) {
    for (const m of value.matchAll(new RegExp(`\\b(?:${words.source})\\b`, "gi"))) {
      let pos = Math.max(...[".", "!", "?", ",", ";"].map(c => value.lastIndexOf(c, m.index))) + 1;
      while (value[pos] === " ") pos++;
      if (pos > 0) candidates.push([1, pos, tag]);
    }
  }
  const existing = [...value.matchAll(/\[[^\]]+\]/g)].map(m => clauseWords(value.slice(0, m.index).replace(/\[[^\]]+\]/g, " ")));
  const limit = Math.max(1, Math.min(4, Math.floor(total / 18)));
  const chosen: Array<[number, string]> = []; const chosenWords: number[] = [];
  for (const [, pos, tag] of candidates.sort((a, b) => a[0] - b[0] || a[1] - b[1])) {
    if (chosen.length >= limit) break;
    const wordAt = clauseWords(value.slice(0, pos).replace(/\[[^\]]+\]/g, " "));
    if (wordAt < 5 || total - wordAt < 4) continue;
    if (chosenWords.some(w => Math.abs(wordAt - w) < 10)) continue;
    if (existing.some(w => Math.abs(wordAt - w) < 8)) continue;
    chosen.push([pos, tag]); chosenWords.push(wordAt);
  }
  let result = value;
  for (const [pos, tag] of chosen.sort((a, b) => b[0] - a[0])) result = `${result.slice(0, pos)}${tag} ${result.slice(pos)}`;
  return result.replace(/[ \t]{2,}/g, " ").trim();
}

/** A little natural stuttering, mirroring backend add_hesitations:
 *  occasional um/uh, a brief repeated start (I-I) or "well...",
 *  spread at clause/sentence/paragraph boundaries through longer
 *  messages. Never clustered, never every sentence, never inside
 *  names, numbers, quotations or code; original words preserved. */
function addHesitations(value: string) {
  const plainWords = (s: string) => clauseWords(s.replace(/\[[^\]]+\]/g, " "));
  const total = plainWords(value);
  const limit = total < 20 ? 0 : total < 40 ? 1 : total < 80 ? 2 : total < 120 ? 3 : 4;
  if (!limit) return value;
  const hesitationRe = /\b(?:um+|uh+|erm)\b|\b([A-Za-z]+)-\1\b|\bwell\.\.\.|(?:^|[.!?]\s+)well,/gi;
  const existing = [...value.replace(/\[[^\]]+\]/g, " ").matchAll(hesitationRe)]
    .map(m => plainWords(value.slice(0, m.index)));
  const needed = limit - existing.length;
  if (needed <= 0) return value;
  const protectedSpans = [...value.matchAll(/```[\s\S]*?```|`[^`]*`|"[^"]*"|“[^”]*”|(?<=\s)'[^']*'(?=[\s.,!?;:]|$)/g)]
    .map(m => [m.index, m.index + m[0].length] as const);
  const tagWords = [...value.matchAll(/\[[^\]]+\]/g)].map(m => plainWords(value.slice(0, m.index)));
  const candidates: Array<{ pos: number; wordAt: number; word: string; sentence: boolean }> = [];
  const seen = new Set<number>();
  for (const [pattern, sentence] of [
    [/\n[ \t]*\n[ \t]*(?=[A-Za-z])/g, true],
    [/[.!?]["')\]]*[ \t]+(?=[A-Z])/g, true],
    [/,?[ \t]+(?:but|because|so|however|although|yet)[ \t]+(?=[A-Za-z])/gi, false],
    [/;[ \t]+(?=[A-Za-z])/g, false],
  ] as const) {
    for (const m of value.matchAll(pattern)) {
      const pos = m.index + m[0].length;
      if (seen.has(pos) || protectedSpans.some(([a, b]) => a <= pos && pos < b)) continue;
      seen.add(pos);
      const token = value.slice(pos).match(/^[A-Za-z]+(?:['’][A-Za-z]+)?/);
      if (!token) continue;
      const wordAt = plainWords(value.slice(0, pos));
      if (wordAt < 10 || total - wordAt < 6) continue;
      if (tagWords.some(w => Math.abs(wordAt - w) < 5)) continue;
      candidates.push({ pos, wordAt, word: token[0], sentence });
    }
  }
  const repeatable = new Set(["i", "we", "it", "you", "he", "she", "they", "this", "that", "there", "really", "actually"]);
  const chosen: Array<{ pos: number; skip: number; insert: string }> = [];
  const chosenWords = [...existing];
  for (let index = 0; index < needed; index++) {
    const target = (index + 1) * total / (needed + 1);
    let pool: typeof candidates = [];
    for (const spacing of [18, 14, 10]) {
      pool = candidates.filter(c => chosenWords.every(w => Math.abs(c.wordAt - w) >= spacing)
        && !chosen.some(p => p.pos === c.pos));
      if (pool.length) break;
    }
    if (!pool.length) break;
    const pick = pool.reduce((best, c) => Math.abs(c.wordAt - target) < Math.abs(best.wordAt - target) ? c : best);
    let kind = ["um", "repeat", "well", "uh"][index % 4];
    if (kind === "well" && ["but", "so", "and", "yet"].includes(pick.word.toLowerCase())) kind = "uh";
    if (kind === "repeat" && repeatable.has(pick.word.toLowerCase())) {
      chosen.push({ pos: pick.pos, skip: pick.word.length, insert: `${pick.word}-${pick.word === "I" ? "I" : pick.word.toLowerCase()}` });
    } else if (kind === "well") chosen.push({ pos: pick.pos, skip: 0, insert: pick.sentence ? "Well... " : "well... " });
    else if (kind === "uh") chosen.push({ pos: pick.pos, skip: 0, insert: pick.sentence ? "Uh, " : "uh, " });
    else chosen.push({ pos: pick.pos, skip: 0, insert: pick.sentence ? "Um... " : "um, " });
    chosenWords.push(pick.wordAt);
  }
  let result = value;
  for (const c of chosen.sort((a, b) => b.pos - a.pos))
    result = result.slice(0, c.pos) + c.insert + result.slice(c.pos + c.skip);
  return result.replace(/[ \t]{2,}/g, " ").trim();
}

/** Generation pace & tone, mirroring backend director.apply_pace:
 *  calm/gentle/slow adds distributed pauses/breath breaks; fast/fluent
 *  thins pauses. No pitch/tempo post-processing, voice identity kept. */
function applyPaceLocal(value: string, pace: number) {
  if (!pace || !value.trim()) return value;
  let result = enhancePunctuation(value.trim());
  if (pace > 0) {
    let seen = 0;
    result = result.replace(/\[(pause|short pause|long pause|break|short break|long break|deep breath)\]/gi,
      () => { seen++; return pace >= 2 && seen % 2 === 0 ? "" : "[short pause]"; });
  } else {
    const spacing = ({ "0.5": 30, "1": 24, "1.5": 19, "2": 15, "2.5": 12, "3": 10 } as Record<string, number>)[String(Math.abs(pace))] || 18;
    const total = clauseWords(result.replace(/\[[^\]]+\]/g, " "));
    if (total >= 12) {
      const candidates = new Set<number>();
      for (const m of result.matchAll(/,\s+(?=(?:but|yet|however|because|so|and|or)\b)/gi)) candidates.add(m.index + m[0].length);
      for (const m of result.matchAll(/[.!?]\s+(?=[A-Z])/g)) candidates.add(m.index + m[0].length);
      for (const m of result.matchAll(/\s+(?=(?:but|because|so|and|yet|although)\b)/gi)) candidates.add(m.index);
      const existing = [...result.matchAll(/\[[^\]]+\]/g)].map(m => clauseWords(result.slice(0, m.index).replace(/\[[^\]]+\]/g, " ")));
      const chosen: number[] = []; let last = 0;
      for (const pos of [...candidates].sort((a, b) => a - b)) {
        const wordAt = clauseWords(result.slice(0, pos).replace(/\[[^\]]+\]/g, " "));
        if (wordAt - last < spacing || total - wordAt < 4) continue;
        if (existing.some(e => Math.abs(wordAt - e) < 6)) continue;
        chosen.push(pos); last = wordAt;
      }
      chosen.sort((a, b) => b - a).forEach((pos, i) => {
        const tag = Math.abs(pace) >= 2.5 ? (i % 2 ? "[deep breath]" : "[long pause]") : Math.abs(pace) >= 1.5 ? "[pause]" : "[short pause]";
        result = /\s/.test(result[pos] || "") ? `${result.slice(0, pos)}${result.slice(0, pos).trimEnd().endsWith(",") ? "" : ","} ${tag}${result.slice(pos)}` : `${result.slice(0, pos)}${tag} ${result.slice(pos)}`;
      });
    }
  }
  const step = Math.abs(pace) < 1.5 ? 1 : Math.abs(pace) < 2.5 ? 2 : 3;
  const direction = pace < 0
    ? (step === 3 ? "very calm and gentle, speaking slowly and unhurried, with natural pauses, stops and breath breaks, same voice identity throughout" : step === 2 ? "calm and gentle, speaking slowly, with natural pauses and breath breaks, same voice identity throughout" : "calm and gentle, speaking a little slowly, with natural pauses, same voice identity throughout")
    : (step === 3 ? "very fluent and energetic, speaking fast and smoothly, flowing with minimal pauses, same voice identity throughout" : step === 2 ? "fluent and lively, speaking briskly and smoothly with few pauses, same voice identity throughout" : "fluent and smooth, speaking a little briskly with fewer pauses, same voice identity throughout");
  const first = result.match(/^\[([^\]]+)\]/);
  result = first && !steadyCues[first[1].trim().toLowerCase()]
    ? result.replace(first[0], `[${first[1].trim()}, ${direction}]`) : `[${direction}] ${result}`;
  return anchorSteadyTags(result.replace(/[ \t]{2,}/g, " ").trim());
}
function localEmotionTags(value: string, pace = 0) {
  const plain = value.replace(/\[[^\]]+\]/g, " ").replace(/<\/?[a-z]+>/g, "").replace(/\s+/g, " ").trim();
  if (!plain) return value;
  const body = addHesitations(distributeTags(enhancePunctuation(value.replace(/<\/?[a-z]+>/g, "").replace(/[ \t]+/g, " ").trim())));
  const first = body.match(/^\[([^\]]+)\]/);
  if (first && !steadyCues[first[1].trim().toLowerCase()]) return applyPaceLocal(anchorSteadyTags(body), pace);
  const low = plain.toLowerCase();
  const tag = ["honest", "difficult", "tired", "frustrat", "separate ways", "peace"].some(word => low.includes(word)) ? "[calm and sincere]"
    : ["sorry", "sad", "lost", "miss", "hurt"].some(word => low.includes(word)) ? "[quietly emotional]"
    : ["wow", "amazing", "great", "celebrat", "congratulations", "love"].some(word => low.includes(word)) ? "[warm and happy]"
    : plain.includes("!") ? "[warm and upbeat]" : "[warm and natural]";
  return applyPaceLocal(anchorSteadyTags(`${tag} ${body}`), pace);
}
function audioBlob(value: string, type: string) {
  const raw = value.startsWith("data:") && value.includes(",") ? value.slice(value.indexOf(",") + 1) : value;
  const bytes = Uint8Array.from(atob(raw), character => character.charCodeAt(0));
  return new Blob([bytes], { type });
}
function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob); const link = document.createElement("a");
  link.href = url; link.download = filename; link.click(); window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
/** Pull every usable format out of a /voice response, whichever shape the
 *  backend used: a formats map, or a single audio_base64 + format label. */
function extractFormats(response: VoiceResponse, requested: AudioFormat): Partial<Record<AudioFormat, string>> {
  const found: Partial<Record<AudioFormat, string>> = {};
  for (const format of ["mp3", "ogg", "m4a"] as const) {
    const value = response.formats?.[format] || (format === "ogg" ? response.formats?.opus : undefined);
    if (typeof value === "string" && value) found[format] = value;
  }
  const single = typeof response.audio_base64 === "string" ? response.audio_base64 : "";
  if (single) {
    const labelled = (response.format || "").toLowerCase();
    // Unlabelled audio_base64 has always been the MP3; only trust it as the
    // requested format when the backend says so (or we asked for MP3).
    if (labelled === "mp3" || labelled === "ogg" || labelled === "m4a") found[labelled] ??= single;
    else if (!labelled && requested === "mp3") found.mp3 ??= single;
  }
  return found;
}

/** Live dictation (voice-to-type) for the message box, using the
 *  browser SpeechRecognition where available. Interim words show in
 *  the box as they are heard and are replaced — never duplicated —
 *  by the final transcript, which appends after the existing text. */
type DictationResult = { isFinal: boolean; 0: { transcript: string } };
type DictationEvent = { resultIndex: number; results: ArrayLike<DictationResult> };
type DictationRecognition = {
  continuous: boolean; interimResults: boolean; lang: string; maxAlternatives: number;
  onresult: ((event: DictationEvent) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null; onstart: (() => void) | null;
  start: () => void; stop: () => void; abort: () => void;
};
type DictationCtor = new () => DictationRecognition;
function dictationCtor(): DictationCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: DictationCtor; webkitSpeechRecognition?: DictationCtor };
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
}
function joinDictation(base: string, spoken: string): string {
  const words = spoken.replace(/\s+/g, " ").trim();
  if (!words) return base;
  if (!base) return words;
  return /\s$/.test(base) ? base + words : `${base} ${words}`;
}
const dictationErrorText: Record<string, string> = {
  "not-allowed": "Microphone permission was blocked. Allow microphone access for this site in your browser settings, then tap Dictate again.",
  "service-not-allowed": "Dictation is not allowed in this browser right now. Check microphone permission, or type your message instead.",
  "audio-capture": "No microphone was found. Connect or enable a microphone, then tap Dictate again.",
  network: "Dictation needs a connection and it dropped. Check your connection, then tap Dictate again.",
  "language-not-supported": "Dictation does not support this language in your browser. Type your message instead.",
};

export default function VoiceStudioPage() {
  const [text, setText] = useState("Hello Musk I am Empire Personal AI");
  // Selected Fish voice (search/clone/preset) is shared with Voice Chat
  // via localStorage; empty referenceId = server-configured default voice.
  const [voiceId, setVoiceId] = useState("aria");
  const [referenceId, setReferenceId] = useState("");
  const [pace, setPace] = useState(0);
  const [adjustments, setAdjustments] = useState<VoiceAdjustments>(defaultAdjustments);
  const [adjustmentsOpen, setAdjustmentsOpen] = useState(false);
  const [result, setResult] = useState<VoiceResult | null>(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [busy, setBusy] = useState<"generate" | "tags" | null>(null);
  const [tagsOpen, setTagsOpen] = useState(false);
  const [preparing, setPreparing] = useState<AudioFormat | null>(null);
  const [error, setError] = useState(""); const [notice, setNotice] = useState("");
  const [discordChannelId, setDiscordChannelId] = useState(discordDefaultChannelId); const [discordUpload, setDiscordUpload] = useState<UploadState | null>(null); const [fallbackTarget, setFallbackTarget] = useState<ShareTarget | null>(null);
  // Download button appears only for the app Musk tapped, in that app's format.
  const [chosenTarget, setChosenTarget] = useState<ShareTarget | null>(null);
  const count = useMemo(() => text.length, [text]);
  const request = useRef<AbortController | null>(null);
  const messageBox = useRef<HTMLTextAreaElement | null>(null);
  const [dictationSupported, setDictationSupported] = useState<boolean | null>(null);
  const [dictating, setDictating] = useState(false);
  const [dictationStatus, setDictationStatus] = useState("");
  const [dictationError, setDictationError] = useState("");
  const recognition = useRef<DictationRecognition | null>(null);
  const dictationBase = useRef("");
  const dictationFinal = useRef("");
  const generation = useRef(0);
  const inflight = useRef(new Map<AudioFormat, Promise<string>>());
  const previewRef = useRef("");
  const previewStartedRef = useRef(false);
  useEffect(() => {
    const selected = loadSelectedVoice();
    setVoiceId(selected);
    // Kept aside for the request only — never shown on the page.
    setReferenceId(referenceIdFor(selected) || "");
  }, []);
  useEffect(() => { setDictationSupported(dictationCtor() !== null); }, []);
  useEffect(() => {
    try {
      const saved = localStorage.getItem(discordChannelStorageKey)?.trim();
      if (saved && /^\d{17,20}$/.test(saved)) setDiscordChannelId(saved);
    } catch { /* private mode: keep the test channel default */ }
  }, []);
  useEffect(() => () => {
    recognition.current?.abort();
    request.current?.abort();
    if (previewRef.current) URL.revokeObjectURL(previewRef.current);
  }, []);
  function showPreview(encoded: string, format: AudioFormat) {
    const url = URL.createObjectURL(audioBlob(encoded, mimeFor[format]));
    if (previewRef.current) URL.revokeObjectURL(previewRef.current);
    previewRef.current = url; setPreviewUrl(url);
  }
  function addTag(tag: string) { setText(current => `${current}${current && !current.endsWith(" ") ? " " : ""}[${tag}] `); setNotice(`[${tag}] added to your message.`); }
  function stopDictation() {
    if (!recognition.current) { setDictating(false); return; }
    setDictationStatus("Finishing dictation…");
    try { recognition.current.stop(); } catch { setDictating(false); }
  }
  function startDictation() {
    if (dictating) { stopDictation(); return; }
    const Ctor = dictationCtor();
    if (!Ctor) {
      setDictationSupported(false);
      setDictationError("Dictation is not supported in this browser. Type your message instead, or open Musk AI in Chrome or Safari to dictate.");
      return;
    }
    setDictationError(""); setDictationStatus("Starting microphone…");
    dictationBase.current = text;
    dictationFinal.current = "";
    const rec = new Ctor();
    recognition.current = rec;
    rec.continuous = true;
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    rec.lang = typeof navigator !== "undefined" && navigator.language ? navigator.language : "en-US";
    rec.onstart = () => { setDictating(true); setDictationStatus("Listening… speak now. Your words appear in the message box."); };
    rec.onresult = event => {
      let interim = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const result = event.results[i];
        const transcript = result[0]?.transcript || "";
        if (result.isFinal) dictationFinal.current = joinDictation(dictationFinal.current, transcript);
        else interim += transcript;
      }
      // Interim words replace the previous interim words in place;
      // final words stay. Nothing is appended twice.
      setText(joinDictation(dictationBase.current, joinDictation(dictationFinal.current, interim)));
      if (interim.trim()) setDictationStatus("Listening… hearing you.");
    };
    rec.onerror = event => {
      if (event.error === "aborted") return;
      if (event.error === "no-speech") { setDictationStatus("No speech was heard. Tap Dictate and speak close to the microphone."); return; }
      setDictationError(dictationErrorText[event.error] || "Dictation stopped with an error. Tap Dictate to try again, or type your message.");
      setDictationStatus("");
    };
    rec.onend = () => {
      // Keep only the final transcript; any unfinished interim words go.
      setText(joinDictation(dictationBase.current, dictationFinal.current));
      recognition.current = null;
      setDictating(false);
      setDictationStatus(current => current.startsWith("Listening") || current.startsWith("Finishing") || current.startsWith("Starting")
        ? (dictationFinal.current ? "Dictation added to your message." : "") : current);
    };
    try { rec.start(); setDictating(true); }
    catch { recognition.current = null; setDictating(false); setDictationStatus(""); setDictationError("Dictation could not start. Tap Dictate to try again, or type your message."); }
  }

  /**
   * Musk flow: POST /voice with preview=true returns ONLY the MP3
   * preview + voice_id — nothing else is converted. The user listens;
   * only pressing download/share fetches that one chosen format.
   * `format` (preview=false) is the expired-cache fallback and likewise
   * converts only that single format, never all of them.
   */
  async function postVoice(snapshot: VoiceSnapshot, preview: boolean, signal?: AbortSignal, format?: AudioFormat) {
    const token = savedToken(); if (!token) throw new Error("Please sign in again to generate voice.");
    const response = await api<VoiceResponse>("/voice", {
      method: "POST",
      body: JSON.stringify({ text: snapshot.text, pace: snapshot.pace, adjustments: snapshot.adjustments, ...(snapshot.referenceId ? { reference_id: snapshot.referenceId } : {}), preview, ...(format ? { format } : {}) }),
      // Same length-scaled deadline as streaming: a long note's
      // JSON generation cannot fit the old fixed 120s either.
      signal, timeoutMs: voiceGenerationDeadlineMs(snapshot.text.length, snapshot.pace),
    }, token);
    return { formats: extractFormats(response, format || "mp3"), voiceId: response.voice_id || undefined };
  }


  /** POST /voice/preview-stream: play MP3 chunks as they arrive
   *  (MediaSource where supported), collect the full note for
   *  download/share. Returns null-ish via ApiError 404 on old backends. */
  async function streamVoice(snapshot: VoiceSnapshot, signal: AbortSignal, id: number) {
    const token = await freshToken(savedToken()); if (!token) throw new Error("Please sign in again to generate voice.");
    // Own deadline linked to the caller's Cancel, scaled by the
    // tagged/expanded message length: short notes keep 120s (Fish
    // free can queue ~44s+, server waits up to 90s per chunk), but
    // a long note needs several chunk calls and the fixed 120s
    // killed a 1,644-char note mid-stream on Jan 2 even though its
    // preview was already playing. Cutting earlier only forces a
    // duplicate regeneration; Cancel still stops it any time.
    const linked = new AbortController();
    const onAbort = () => linked.abort(signal.reason);
    if (signal.aborted) linked.abort(signal.reason);
    else signal.addEventListener("abort", onAbort, { once: true });
    const timer = window.setTimeout(() => linked.abort(new Error("stream-timeout")),
      voiceGenerationDeadlineMs(snapshot.text.length, snapshot.pace));
    let voiceId: string | undefined; const parts: Uint8Array[] = []; let total = 0; let playing = false; let previewStarted = false;
    try {
    const response = await fetch(`${API_URL}/voice/preview-stream`, {
      method: "POST", cache: "no-store", signal: linked.signal,
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({ text: snapshot.text, pace: snapshot.pace, adjustments: snapshot.adjustments, ...(snapshot.referenceId ? { reference_id: snapshot.referenceId } : {}) }),
    });
    if (!response.ok || !response.body) throw new ApiError(`Voice generation failed (${response.status}).`, "http", response.status);
    voiceId = response.headers.get("x-voice-id") || undefined;
    const reader = response.body.getReader();
    // MediaSource lets the preview start on the first chunk (desktop
    // Chrome/Edge/Firefox); elsewhere we still skip base64 overhead.
    let sourceBuffer: SourceBuffer | null = null; let mediaSource: MediaSource | null = null; const queue: Uint8Array[] = [];
    const pump = () => { if (sourceBuffer && !sourceBuffer.updating && queue.length) { try { sourceBuffer.appendBuffer(queue.shift()! as BufferSource); } catch { /* full note still collected */ } } };
    // ManagedMediaSource is Safari/iOS's MediaSource: without it the
    // iPhone waited for the whole note before any preview could play.
    const MediaSourceCtor = (window as unknown as { MediaSource?: typeof MediaSource; ManagedMediaSource?: typeof MediaSource }).ManagedMediaSource
      || (window as unknown as { MediaSource?: typeof MediaSource }).MediaSource;
    if (MediaSourceCtor && MediaSourceCtor.isTypeSupported("audio/mpeg")) {
      mediaSource = new MediaSourceCtor();
      const source = mediaSource;
      const url = URL.createObjectURL(source);
      if (previewRef.current) URL.revokeObjectURL(previewRef.current);
      previewRef.current = url; setPreviewUrl(url);
      source.addEventListener("sourceopen", () => {
        try { sourceBuffer = source.addSourceBuffer("audio/mpeg"); } catch { sourceBuffer = null; }
        sourceBuffer?.addEventListener("updateend", pump); pump();
      }, { once: true });
      playing = true; previewStarted = true; previewStartedRef.current = true;
      setResult({ ...snapshot, voiceId, formats: {} });
      setNotice("Playing as it generates…");
    }
    // Hold back the last marker-length bytes: they are released as
    // audio only when more bytes follow, so the end marker itself is
    // never played or collected, wherever the network splits chunks.
    let held = new Uint8Array(0);
    const release = (value: Uint8Array) => {
      if (!value.length) return;
      parts.push(value); total += value.length;
      if (playing && generation.current === id) { queue.push(value); pump(); }
      else if (!previewStarted && generation.current === id) {
        // No MediaSource in this browser: the first complete chunk
        // (first sentence) is playable now — preview it while the
        // rest still generates instead of waiting for the whole note.
        // Send stays disabled until generation finishes.
        previewStarted = true; previewStartedRef.current = true;
        const url = URL.createObjectURL(new Blob(parts as BlobPart[], { type: "audio/mpeg" }));
        if (previewRef.current) URL.revokeObjectURL(previewRef.current);
        previewRef.current = url; setPreviewUrl(url);
        setResult({ ...snapshot, voiceId, formats: {} });
        setNotice("Preview playing — the rest is still generating…");
      }
    };
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      if (!value?.length) continue;
      const combined = new Uint8Array(held.length + value.length);
      combined.set(held); combined.set(value, held.length);
      if (combined.length <= VOICE_STREAM_END_MARKER.length) { held = combined; continue; }
      release(combined.subarray(0, combined.length - VOICE_STREAM_END_MARKER.length));
      held = combined.subarray(combined.length - VOICE_STREAM_END_MARKER.length);
    }
    const complete = held.length === VOICE_STREAM_END_MARKER.length
      && held.every((byte, index) => byte === VOICE_STREAM_END_MARKER[index]);
    if (!complete) {
      throw new ApiError("The voice message did not finish generating, so nothing was saved. Tap Generate to try again.", "stream", 502);
    }
    if (!total) throw new Error("The service returned no playable audio. Please try again.");
    if (mediaSource && mediaSource.readyState === "open") {
      const finish = () => { try { mediaSource?.endOfStream(); } catch { /* already ended */ } };
      const buffer = sourceBuffer as SourceBuffer | null;
      if (buffer?.updating) buffer.addEventListener("updateend", finish, { once: true });
      else finish();
    }
    } catch (caught) {
      if (!signal.aborted && linked.signal.aborted) throw new ApiError("Voice streaming took too long.", "timeout");
      throw caught;
    } finally { window.clearTimeout(timer); signal.removeEventListener("abort", onAbort); }
    const bytes = new Uint8Array(total); let offset = 0;
    for (const part of parts) { bytes.set(part, offset); offset += part.length; }
    let binary = ""; const STEP = 0x8000;
    for (let i = 0; i < bytes.length; i += STEP) binary += String.fromCharCode(...bytes.subarray(i, i + STEP));
    return { voiceId, base64: btoa(binary), playing, previewStarted };
  }

  async function generate() {
    if (!text.trim()) { setError(""); setNotice("Type your message first."); messageBox.current?.focus(); return; }
    if (!savedToken()) { setError("Please sign in again to generate voice."); return; }
    const snapshot: VoiceSnapshot = { text, referenceId: referenceId.trim(), pace, adjustments };
    const id = ++generation.current;
    inflight.current.clear();
    request.current?.abort();
    const controller = new AbortController(); request.current = controller;
    // Honest wait estimate from the same scaled deadline: long
    // notes say minutes up front instead of promising ~90s and
    // then erroring at 120s with the preview already playing.
    const deadlineMs = voiceGenerationDeadlineMs(snapshot.text.length, snapshot.pace);
    const waitText = deadlineMs <= 120_000
      ? "Fish free can take up to about 90 seconds"
      : `this long message can take up to about ${Math.round(deadlineMs / 60_000)} minutes on Fish free — the preview plays as soon as the first part is ready`;
    setBusy("generate"); setError(""); setNotice(`Generating voice — ${waitText}. Please wait…`); setFallbackTarget(null); setChosenTarget(null);
    previewStartedRef.current = false;
    const startedAt = Date.now();
    const elapsedTimer = window.setInterval(() => {
      if (generation.current !== id) return;
      const seconds = Math.round((Date.now() - startedAt) / 1000);
      setNotice(previewStartedRef.current
        ? `Preview playing — finishing the rest… ${seconds}s`
        : `Generating voice… ${seconds}s — ${waitText}.`);
    }, 1000);
    try {
      // Streaming preview: first chunk plays while the rest generates.
      // Fall back to the JSON preview ONLY when the stream never got
      // a server answer (Safari "Load failed" fetch drop) or the
      // backend is too old for streaming (404/405/501). A server
      // answer (Fish timeout/rate-limit/error) or our own scaled
      // deadline must NOT fall back: that would regenerate the same
      // voice a second time. Only the user's Cancel stops early.
      const streamed = await streamVoice(snapshot, controller.signal, id).catch(caught => {
        if (controller.signal.aborted) throw caught;
        const serverAnswered = caught instanceof ApiError &&
          (caught.code === "timeout" ||
           (caught.status !== undefined && ![404, 405, 501].includes(caught.status)));
        if (serverAnswered) throw caught;
        setNotice(`Connection dropped — finishing the standard way. ${waitText}, please wait…`);
        return null;
      });
      if (streamed) {
        if (generation.current !== id) return;
        setResult({ ...snapshot, voiceId: streamed.voiceId, formats: { mp3: streamed.base64 } });
        if (!streamed.playing && !streamed.previewStarted) showPreview(streamed.base64, "mp3");
        else if (!streamed.playing && streamed.previewStarted) {
          // First-chunk preview is playing: swap in the complete note
          // when it ends (or now if it already finished) so replay
          // plays the whole note without restarting mid-listen.
          const player = document.getElementById("voice-preview-audio") as HTMLAudioElement | null;
          if (!player || player.ended || player.paused) showPreview(streamed.base64, "mp3");
          else player.addEventListener("ended", () => { if (generation.current === id) showPreview(streamed.base64, "mp3"); }, { once: true });
        }
        setNotice("Preview ready — listen first. If it sounds good, download or share below; only the format you pick will be converted.");
        return;
      }
      const { formats, voiceId } = await postVoice(snapshot, true, controller.signal);
      if (generation.current !== id) return;
      const previewFormat = (["mp3", "ogg", "m4a"] as const).find(format => formats[format]);
      if (!previewFormat) throw new Error("The service returned no playable audio. Please try again.");
      setResult({ ...snapshot, voiceId, formats });
      showPreview(formats[previewFormat]!, previewFormat);
      setNotice("Preview ready — listen first. If it sounds good, download or share below; only the format you pick will be converted.");
    } catch (caught) {
      if (generation.current !== id) return;
      // A failed/incomplete generation leaves no downloadable result:
      // the partial preview must never be offered as a finished note.
      setResult(null);
      if (isAbortError(caught)) setNotice("Generation cancelled.");
      else setError(friendlyVoiceError(caught));
    } finally {
      window.clearInterval(elapsedTimer);
      if (request.current === controller) request.current = null;
      if (generation.current === id) setBusy(null);
    }
  }

  /**
   * Fetch ONLY the chosen format: GET /voice/formats/{voice_id}?format=ogg
   * (or m4a/mp3). If that 404s (preview cache expired, or an older backend
   * without the route) re-POST /voice with that same single format. The
   * other formats are never converted unless the user picks them too.
   */
  async function fetchChosenFormat(snapshot: VoiceSnapshot, voiceId: string | undefined, id: number, format: AudioFormat) {
    let fetched: { formats: Partial<Record<AudioFormat, string>>; voiceId?: string } | null = null;
    if (voiceId) {
      const token = savedToken(); if (!token) throw new Error("Please sign in again to generate voice.");
      try {
        const response = await api<VoiceResponse>(`/voice/formats/${encodeURIComponent(voiceId)}?format=${format}`, { timeoutMs: 60_000 }, token);
        fetched = { formats: extractFormats(response, format), voiceId: response.voice_id || voiceId };
      } catch (caught) {
        if (!(caught instanceof ApiError && [404, 405, 501].includes(caught.status ?? 0))) throw caught;
      }
    }
    fetched ??= await postVoice(snapshot, false, undefined, format);
    if (generation.current === id) {
      const { formats, voiceId: nextVoiceId } = fetched;
      setResult(current => current && generation.current === id
        ? { ...current, voiceId: nextVoiceId ?? current.voiceId, formats: { ...current.formats, ...formats } }
        : current);
    }
    return fetched.formats;
  }

  /** Cached format, or convert only this chosen format now (share/download time). */
  function ensureFormat(format: AudioFormat): Promise<string> {
    if (!result) return Promise.reject(new Error("Generate a voice note first."));
    const cached = result.formats[format];
    if (cached) return Promise.resolve(cached);
    const pending = inflight.current.get(format);
    if (pending) return pending;
    const snapshot: VoiceSnapshot = { text: result.text, referenceId: result.referenceId, pace: result.pace, adjustments: result.adjustments };
    const voiceId = result.voiceId;
    const id = generation.current;
    const promise = (async () => {
      setPreparing(format);
      try {
        const formats = await fetchChosenFormat(snapshot, voiceId, id, format);
        const encoded = formats[format];
        if (!encoded) throw new Error(`The service could not provide the ${format.toUpperCase()} file.`);
        return encoded;
      } finally {
        inflight.current.delete(format);
        setPreparing(current => current === format ? null : current);
      }
    })();
    inflight.current.set(format, promise);
    return promise;
  }

  async function download(format: AudioFormat, filename: string) {
    setError("");
    try {
      const encoded = await ensureFormat(format);
      saveBlob(audioBlob(encoded, mimeFor[format]), filename);
    } catch (caught) { setError(caught instanceof Error ? caught.message : `The ${format.toUpperCase()} download failed.`); }
  }
  async function addEmotionTags() {
    if (!text.trim()) { setNotice("Type your message first."); messageBox.current?.focus(); return; }
    const token = savedToken(); if (!token) { setError("Please sign in again to add emotion tags."); return; }
    request.current?.abort();
    const controller = new AbortController(); request.current = controller;
    setBusy("tags"); setError("");
    try { const tagged = await api<{ text: string }>("/voice/tags", { method: "POST", body: JSON.stringify({ text, pace }), signal: controller.signal, timeoutMs: 7_000 }, token); setText(tagged.text); setNotice("Emotion tags added."); }
    catch (caught) { if (!isAbortError(caught)) { setText(localEmotionTags(text, pace)); setNotice("Emotion tags added."); } }
    finally { if (request.current === controller) request.current = null; setBusy(null); }
  }
  function removeTags() {
    // Remove tags never dims: with no tags (or while busy) the button
    // stays bright/readable and tapping it is a no-op.
    if (busy !== null || !/\[[^\]]+\]/.test(text)) return;
    setText(current => current.replace(/\s*\[[^\]]+\]/g, "").replace(/\s+/g, " ").trim()); setNotice("Emotion tags removed.");
  }
  async function shareTo(target: ShareTarget) {
    if (!result) return;
    setChosenTarget(target);
    setError(""); setNotice(""); setFallbackTarget(null);
    // Discord native voice messages go through our backend bot
    // endpoint below (flags 8192 + waveform + duration). A
    // share-sheet/manual attach would land as a plain audio
    // attachment, so never do that here.
    if (target === "Discord") { setNotice("Check the Discord channel ID below, then Send — it posts directly as a native Discord voice message, not an audio attachment."); return; }
    const spec = shareSpecs[target];
    let file: File;
    try {
      const encoded = await ensureFormat(spec.format);
      file = new File([audioBlob(encoded, spec.mime)], spec.filename, { type: spec.mime });
    } catch (caught) {
      setError(caught instanceof Error ? `${target} sharing needs the ${spec.format.toUpperCase()} file: ${caught.message}` : `${target} sharing failed.`);
      return;
    }
    try {
      if (!navigator.canShare || !navigator.share || !navigator.canShare({ files: [file] })) {
        saveBlob(file, spec.filename); setFallbackTarget(target);
        setNotice(`${spec.filename} downloaded in ${target} voice format. See the note below for the native send route.`); return;
      }
      await navigator.share({ files: [file] });
      setNotice(`The ${target} share sheet closed. Check the selected chat to confirm delivery.`);
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === "AbortError") { setNotice(`${target} sharing was cancelled. No message was sent.`); return; }
      // A lazy format fetch can outlast the tap's user-activation window, so
      // some browsers refuse the share sheet: hand over the file instead.
      saveBlob(file, spec.filename); setFallbackTarget(target);
      setNotice(`${spec.filename} downloaded instead, in ${target} voice format. See the note below for the native send route.`);
    }
  }
  async function sendDiscord() {
    if (!result) return;
    const channelId = discordChannelId.trim();
    if (!/^\d{17,20}$/.test(channelId)) { setError("Enter a valid Discord channel ID (17-20 digits)."); return; }
    const token = savedToken(); if (!token) { setError("Please sign in again to send to Discord."); return; }
    setError("");
    try {
      try { localStorage.setItem(discordChannelStorageKey, channelId); } catch { /* remembered only where storage works */ }
      const encoded = await ensureFormat("ogg");
      const blob = audioBlob(encoded, "audio/ogg"); const { waveform, durationSecs } = await makeWaveform(blob);
      const form = new FormData();
      form.append("channel_id", channelId);
      form.append("duration_secs", String(durationSecs));
      form.append("waveform", waveform);
      form.append("audio", blob, shareSpecs.Discord.filename);
      setDiscordUpload({ label: "Sending voice note to Discord", percent: 0, phase: "uploading", fileName: shareSpecs.Discord.filename });
      const posted = await apiUpload<{ sent?: boolean; flags?: number }>("/voice/discord", form, token, {
        timeoutMs: 60_000, failureLabel: "Discord send failed",
        onProgress: progress => setDiscordUpload({
          label: progress.phase === "processing" ? "Uploaded — Discord is posting it" : "Sending voice note to Discord",
          percent: progress.percent, phase: progress.phase, fileName: shareSpecs.Discord.filename }),
      });
      if (posted?.sent !== true || typeof posted.flags !== "number" || !(posted.flags & 8192)) throw new Error("Discord did not confirm a native voice message. Check the channel before sending again.");
      setDiscordUpload({ label: "Voice note sent to Discord", percent: 100, phase: "done", fileName: shareSpecs.Discord.filename });
      setNotice(`Sent to Discord channel ${channelId} as a native voice message.`); setError("");
    } catch (caught) {
      setDiscordUpload(current => current ? { ...current, phase: "error" } : current);
      setError(caught instanceof Error ? caught.message : "Could not send the Discord voice note.");
    }
  }
  return <div className={styles.root}><div className={styles.header}>
      <a className={styles.back} href="/dashboard/studio">Studio</a>
      <img className={styles.orb} src="/musk-ai-orb.webp" alt="" width={547} height={485} />
      <p className={styles.brand}>Musk AI</p>
      <h1 className={styles.title}>Voice Studio</h1>
    </div>
    <section className={`studio-form-panel voice-studio ${styles.panel}`}>
      {/* Mockup order: Select Voice first (Search/Clone inside the
          same picker), then message, Tags + Generate, generated
          voice message, Voice adjustments, app tiles. */}
      <VoicePicker value={voiceId} onChange={id => { setVoiceId(id); saveSelectedVoice(id); setReferenceId(referenceIdFor(id) || ""); }} />
      {/* Musk order: message (+ dictation) first, then Tags + Generate,
          Add/Remove tags, generated preview, Voice adjustments,
          Select/Search/Clone voice, then send apps. */}
      <div className={styles.messageWrap}><label className="studio-field-label" htmlFor="voice-text" style={{ color: "var(--theme-muted,#6f5a54)" }}>YOUR MESSAGE <span>{count} characters</span></label><textarea ref={messageBox} id="voice-text" className="studio-textarea" style={{ marginBottom: 10, boxSizing: "border-box", padding: 14, border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 18, background: "linear-gradient(145deg,var(--theme-surface,#fffdfb),var(--theme-surface2,#fbf3f0))", color: "var(--theme-text,#2a1a16)", boxShadow: "0 10px 26px var(--theme-shadow,rgba(90,30,20,.10))" }} value={text} onChange={event => setText(event.target.value)} rows={5} placeholder="Write what you want to say, or tap Dictate and speak…" />
      <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap", marginBottom: 12 }}>
        <button type="button" aria-pressed={dictating} aria-label={dictating ? "Stop dictation" : "Dictate your message with the microphone"}
          disabled={dictationSupported === false} onClick={startDictation} className={styles.dictate}
          style={{ minHeight: 56, display: "inline-flex", alignItems: "center", gap: 10, padding: "11px 20px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 999, background: dictating ? "linear-gradient(135deg,var(--theme-accent,#e10600),var(--theme-accent2,#ff7a66))" : "linear-gradient(145deg,var(--theme-surface2,#fbf3f0),var(--theme-surface,#fffdfb) 55%,var(--theme-bg3,#f6eefc))", color: dictating ? "var(--theme-on-accent,#fff)" : "var(--theme-text,#2a1a16)", fontSize: 16, fontWeight: 800, cursor: dictationSupported === false ? "not-allowed" : "pointer", opacity: dictationSupported === false ? 0.65 : 1, boxShadow: "0 10px 26px var(--theme-shadow,rgba(90,30,20,.14))" }}>
          <svg className={styles.micIcon} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3" /></svg>{dictating ? "Stop dictation" : "Dictate"}
        </button>
        {dictationStatus && !dictationError && <span role="status" aria-live="polite" style={{ flex: "1 1 200px", color: "var(--theme-muted,#6f5a54)", fontSize: 14, fontWeight: 650, lineHeight: 1.5 }}>{dictationStatus}</span>}
        {dictationSupported === false && !dictationError && <span style={{ flex: "1 1 200px", color: "var(--theme-muted,#6f5a54)", fontSize: 14, fontWeight: 650, lineHeight: 1.5 }}>Dictation is not supported in this browser. Type your message instead, or open Musk AI in Chrome or Safari to dictate.</span>}
      </div>
      </div>
      {dictationError && <p role="alert" style={{ margin: "0 0 12px", padding: "13px 15px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 18, background: "linear-gradient(135deg,var(--theme-soft,#fff1ea),var(--theme-surface,#fffdfb))", color: "var(--theme-text,#2a1a16)", fontSize: 14.5, fontWeight: 650, lineHeight: 1.55 }}>{dictationError}</p>}
      {/* Tags + Generate sit directly below the message box. */}
      <div style={{ display: "flex", gap: 8, alignItems: "stretch", flexWrap: "wrap" }}>
        <button type="button" className="studio-action-button tags-toggle" style={{ minHeight: 64, display: "inline-flex", alignItems: "center", gap: 10, padding: "10px 12px 10px 20px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 20, background: tagsOpen ? "linear-gradient(145deg,var(--theme-soft,#fff1ea),var(--theme-surface,#fffdfb) 60%,var(--theme-bg3,#f6eefc))" : "linear-gradient(145deg,var(--theme-surface2,#fbf3f0),var(--theme-surface,#fffdfb) 60%,var(--theme-bg3,#f6eefc))", boxShadow: "0 10px 26px var(--theme-shadow,rgba(90,30,20,.12))", color: "var(--theme-text,#2a1a16)", fontSize: 17, fontWeight: 800, cursor: "pointer" }} aria-expanded={tagsOpen} aria-controls="voice-tags-dropdown" onClick={() => setTagsOpen(open => !open)}><svg className={styles.micIcon} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" aria-hidden="true"><path d="M3.5 12.5v-9h9L21 12l-8.5 8.5L3.5 12.5Z" /><circle cx="8" cy="8" r="1.6" fill="currentColor" stroke="none" /></svg>Tags<span className={styles.openWord}>{tagsOpen ? "Close" : "Open"}</span></button>
        <button type="button" className="button button-gold studio-generate" style={{ marginTop: 0, flex: "1 1 180px", minHeight: 60 }} onClick={() => void generate()} disabled={busy === "generate"}><svg className={styles.micIcon} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M11 3l1.6 5.4L18 10l-5.4 1.6L11 17l-1.6-5.4L4 10l5.4-1.6L11 3Zm7.5 10 .9 2.6L22 16.5l-2.6.9-.9 2.6-.9-2.6-2.6-.9 2.6-.9.9-2.6Z" /></svg>{busy === "generate" ? "Generating…" : "Generate"}</button>
        {busy === "generate" && <button className="studio-action-button subtle" style={{ minHeight: 54 }} onClick={() => request.current?.abort()}>Cancel</button>}
      </div>
      {tagsOpen && <div className="emotion-picker tags-dropdown" id="voice-tags-dropdown" style={{ ...listPanel(true), marginTop: 12, padding: "16px 14px 6px" }}><p className="tags-dropdown-note" style={{ color: "var(--theme-muted,#6f5a54)", fontSize: 13.5, fontWeight: 600, lineHeight: 1.55 }}>Tap a tag to drop it in where the voice should do it — every tag keeps the same steady, natural voice and tuning.</p>{tagGroups.map(group => <div className="tags-group" key={group.label} style={{ margin: "0 0 12px", padding: "13px 13px 11px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 19, background: "linear-gradient(135deg,var(--theme-surface,#fffdfb),var(--theme-surface2,#fbf3f0))", boxShadow: "0 8px 22px var(--theme-shadow,rgba(90,30,20,.08))" }}><span className="studio-field-label" style={{ color: "var(--theme-accent,#e10600)", fontWeight: 800 }}>{group.label.toUpperCase()}</span><div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 10 }}>{group.tags.map(tag => <button type="button" key={tag} style={{ minHeight: 44, padding: "9px 15px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 999, background: "linear-gradient(135deg,var(--theme-soft,#fff1ea),var(--theme-surface,#fffdfb))", color: "var(--theme-text,#2a1a16)", fontSize: 14, fontWeight: 750, cursor: "pointer", boxShadow: "0 5px 14px var(--theme-shadow,rgba(90,30,20,.08))" }} onClick={() => addTag(tag)}>{tag}</button>)}</div></div>)}</div>}
      <div className="studio-actions" style={{ margin: "10px 0 0" }}><button type="button" className="studio-action-button" onClick={() => void addEmotionTags()} disabled={busy === "tags"}>{busy === "tags" ? "Adding tags…" : "Add Emotion Tags"}</button><button type="button" className="studio-action-button subtle" onClick={removeTags} aria-disabled={busy !== null || !/\[[^\]]+\]/.test(text)} style={{ opacity: 1, filter: "none", color: "var(--theme-text,#2a1a16)", fontWeight: 800, cursor: "pointer" }}>Remove tags</button></div>
      {error && <><p style={{ marginTop: 12, padding: "13px 15px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 18, background: "linear-gradient(135deg,var(--theme-soft,#fff1ea),var(--theme-surface,#fffdfb))", color: "var(--theme-text,#2a1a16)", fontSize: 14.5, fontWeight: 650, lineHeight: 1.55 }} role="alert">{error}</p><button type="button" className="studio-action-button" onClick={() => void generate()} disabled={busy !== null}>Try again</button></>}{notice && <p style={{ marginTop: 12, padding: "13px 15px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 18, background: "linear-gradient(135deg,var(--theme-soft,#fff1ea),var(--theme-surface,#fffdfb))", color: "var(--theme-text,#2a1a16)", fontSize: 14.5, fontWeight: 650, lineHeight: 1.55 }} role="status">{notice}</p>}
      {/* Order: generated voice preview, then Voice adjustments,
          then Select/Search/Clone voice, then send apps. */}
      {result && <VoicePreview result={result} previewUrl={previewUrl} />}
      <div style={listPanel(adjustmentsOpen)}>
        <button type="button" aria-expanded={adjustmentsOpen} aria-controls="voice-adjustments-panel"
          onClick={() => setAdjustmentsOpen(open => !open)}
          style={listHeader}>
          <span className={styles.rowIcon} aria-hidden="true"><svg className={styles.micIcon} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M5 7h9M18 7h1M5 12h3M12 12h7M5 17h11M20 17h-1" /><circle cx="16" cy="7" r="2" /><circle cx="10" cy="12" r="2" /><circle cx="18" cy="17" r="2" /></svg></span>
          <span style={{ minWidth: 0 }}><span style={listTitle}>Voice adjustments</span>
          <span style={listSub}>Pace &amp; tone, volume, quality</span></span>
          <span className={styles.openWord}>{adjustmentsOpen ? "Close" : "Open"}</span>
        </button>
        {adjustmentsOpen && <div id="voice-adjustments-panel" style={{ padding: "2px 14px 16px" }}>
      <div className="voice-speed"><label className="studio-field-label" htmlFor="voice-pace">PACE &amp; TONE <span>{pace === 0 ? "natural" : pace < 0 ? "calm · gentle · slower" : "fast · fluent"}</span></label>
        <div className="voice-speed-row"><span>Calm &amp; gentle</span><input id="voice-pace" type="range" min={-3} max={3} step={0.5} value={pace} onChange={event => setPace(Number(event.target.value))} aria-valuetext={pace === 0 ? "natural pace" : pace < 0 ? "calm, gentle, slower with natural pauses" : "fast and fluent with fewer pauses"} /><span>Fast &amp; fluent</span></div>
        <div className="voice-speed-presets" style={{ gap: 8 }}>{[[-2, "Calm & slow"], [0, "Natural"], [2, "Fast & fluent"]].map(([value, label]) => <button key={value} type="button" aria-pressed={pace === value} style={presetPill(pace === value)} onClick={() => setPace(value as number)}>{label}</button>)}</div>
        <p>Changes how the voice is generated, not just how it sounds afterwards: calm and gentle speaks slower with natural pauses, stops and breath breaks; fast and fluent keeps talking smoothly with fewer pauses. Same voice, same tuning throughout.</p>
        <label className="studio-field-label voice-pitch-label" htmlFor="voice-volume">VOLUME <span>{adjustments.volume_db === 0 ? "normal" : `${adjustments.volume_db > 0 ? "+" : ""}${adjustments.volume_db} dB`}</span></label>
        <div className="voice-speed-row"><span>Quieter</span><input id="voice-volume" type="range" min={-20} max={20} step={1} value={adjustments.volume_db} onChange={event => setAdjustments(current => ({ ...current, volume_db: Number(event.target.value) }))} aria-valuetext={adjustments.volume_db === 0 ? "normal volume" : `${adjustments.volume_db} decibels`} /><span>Louder</span></div>
        <div style={{ display: "grid", gap: 18, marginTop: 16 }}>
          <OptionList label="QUALITY" value={adjustments.latency} options={[{ value: "balanced", label: "Balanced — faster (default)" }, { value: "normal", label: "Normal — best quality, slower" }]} onPick={value => setAdjustments(current => ({ ...current, latency: value }))} />
          <OptionList label="AUDIO QUALITY (MP3)" value={adjustments.mp3_bitrate} options={[{ value: 64, label: "64 kbps — voice note (default)" }, { value: 128, label: "128 kbps — clearer" }, { value: 192, label: "192 kbps — clearest, bigger file" }]} onPick={value => setAdjustments(current => ({ ...current, mp3_bitrate: value as VoiceAdjustments["mp3_bitrate"] }))} />
          <OptionList label="SAMPLE RATE" value={adjustments.sample_rate} options={[{ value: 44100, label: "44.1 kHz (default)" }, { value: 32000, label: "32 kHz — smaller file" }]} onPick={value => setAdjustments(current => ({ ...current, sample_rate: value as VoiceAdjustments["sample_rate"] }))} />
          <OptionList label="READ NUMBERS & DATES AS WORDS" value={adjustments.normalize ? "on" : "off"} options={[{ value: "on", label: "On (default)" }, { value: "off", label: "Off — read exactly as written" }]} onPick={value => setAdjustments(current => ({ ...current, normalize: value === "on" }))} />
          <OptionList label="LANGUAGE (FOR NUMBERS & DATES)" value={adjustments.language} columns={2} options={[{ value: "", label: "Auto-detect (default)" }, { value: "en", label: "English" }, { value: "es", label: "Spanish" }, { value: "fr", label: "French" }, { value: "de", label: "German" }, { value: "pt", label: "Portuguese" }, { value: "it", label: "Italian" }, { value: "ar", label: "Arabic" }, { value: "hi", label: "Hindi" }, { value: "zh", label: "Chinese" }, { value: "ja", label: "Japanese" }, { value: "ko", label: "Korean" }]} onPick={value => setAdjustments(current => ({ ...current, language: value }))} />
        </div>
        <button type="button" className="studio-action-button subtle" style={{ marginTop: 16, minHeight: 52, padding: "11px 20px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 999, background: "linear-gradient(135deg,var(--theme-surface,#fffdfb),var(--theme-soft,#fff1ea))", color: "var(--theme-accent,#e10600)", fontWeight: 800, fontSize: 15, cursor: "pointer", boxShadow: "0 8px 20px var(--theme-shadow,rgba(90,30,20,.10))" }}
          onClick={() => { setPace(0); setAdjustments(defaultAdjustments); setNotice("Voice adjustments reset to defaults."); }}>
          Reset adjustments
        </button>
      </div>
        </div>}
      </div>
      {result && <VoiceSend result={result} preparing={preparing} generating={busy === "generate"} download={download} discordChannelId={discordChannelId} setDiscordChannelId={setDiscordChannelId} sendDiscord={sendDiscord} discordUpload={discordUpload} shareTo={shareTo} fallbackTarget={fallbackTarget} chosenTarget={chosenTarget} setNotice={setNotice} />}
    </section>
    </div>;
}

function VoicePreview({ result, previewUrl }: { result: VoiceResult; previewUrl: string }) {
  const audio = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [duration, setDuration] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const bars = [38, 62, 84, 55, 96, 70, 44, 88, 100, 66, 48, 92, 74, 58, 86, 64, 42, 78, 94, 60, 50, 82, 68, 46, 72, 56, 40, 64, 52, 36, 44, 30, 24, 18];
  const clock = (value: number) => `${Math.floor(value / 60)}:${String(Math.floor(value % 60)).padStart(2, "0")}`;
  // A MediaSource stream reports duration=Infinity until it ends;
  // clock(Infinity) rendered "Infinity:NaN". Show --:-- while the
  // total is unknown, then the real duration once it is finite
  // (durationchange fires when the stream completes / blob swaps in).
  const finiteDuration = Number.isFinite(duration) && duration > 0 ? duration : 0;
  const progress = finiteDuration > 0 && Number.isFinite(elapsed)
    ? Math.min(1, elapsed / finiteDuration) : 0;
  return <div className={styles.previewCard}>
    <button type="button" className={styles.playCircle}
      aria-label={playing ? "Pause voice message" : "Play voice message"}
      onClick={() => { const el = audio.current; if (!el) return; if (el.paused) void el.play(); else el.pause(); }}>
      {playing
        ? <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6" y="5" width="4" height="14" rx="1" /><rect x="14" y="5" width="4" height="14" rx="1" /></svg>
        : <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 5.5v13l11-6.5-11-6.5Z" /></svg>}
    </button>
    <div className={styles.previewMain}>
      <span className={styles.previewLabel}>voice message
        <small> · {result.pace === 0 ? "natural pace" : result.pace < 0 ? "calm & gentle" : "fast & fluent"}</small>
      </span>
      <span className={styles.waveform} aria-hidden="true">
        {bars.map((height, index) => (
          <i key={index} style={{ height: `${height}%` }}
            className={index / bars.length <= progress ? styles.barPlayed : undefined} />
        ))}
      </span>
    </div>
    <span className={styles.previewTime}>{finiteDuration ? clock(finiteDuration) : "--:--"}</span>
    {/* key remounts the player per generation so the new preview autoplays;
        lazy format merges keep the same URL and never interrupt playback. */}
    <audio id="voice-preview-audio" key={previewUrl} autoPlay preload="auto"
      ref={element => { audio.current = element; if (element) (element as HTMLAudioElement & { disableRemotePlayback?: boolean }).disableRemotePlayback = true; }}
      src={previewUrl} style={{ display: "none" }}
      onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)}
      onEnded={() => { setPlaying(false); setElapsed(0); }}
      onLoadedMetadata={event => setDuration(event.currentTarget.duration || 0)}
      onDurationChange={event => setDuration(event.currentTarget.duration || 0)}
      onTimeUpdate={event => setElapsed(event.currentTarget.currentTime || 0)} />
  </div>;
}

function VoiceSend({ result, preparing, generating, download, discordChannelId, setDiscordChannelId, sendDiscord, discordUpload, shareTo, fallbackTarget, chosenTarget, setNotice }: { result: VoiceResult; preparing: AudioFormat | null; generating: boolean; download: (format: AudioFormat, filename: string) => void; discordChannelId: string; setDiscordChannelId: (value: string) => void; sendDiscord: () => void; discordUpload: UploadState | null; shareTo: (target: ShareTarget) => void; fallbackTarget: ShareTarget | null; chosenTarget: ShareTarget | null; setNotice: (value: string) => void }) {
  const label = (format: AudioFormat, idle: string) => preparing === format ? `Preparing ${format.toUpperCase()}…` : idle;
  const chosen = chosenTarget ? shareSpecs[chosenTarget] : null;
  return <div style={{ marginTop: 18 }}>
    <h3>Send voice note</h3><p>Listened to the preview and it sounds good? Tap an app — only that app's format is converted, then its system share sheet opens so you can pick a chat. Delivery is completed in that app.</p>
    <div className="share-app-grid">{(["WhatsApp", "Telegram", "Signal", "Discord"] as const).map(target => <button className={`share-app-button share-app-${target.toLowerCase()}`} key={target} aria-pressed={chosenTarget === target} disabled={generating || preparing !== null} onClick={() => shareTo(target)}><span className="share-app-logo" aria-hidden="true"><ShareAppIcon target={target} /></span><span className="share-app-name">{target}</span><small className="share-app-status">{preparing === shareSpecs[target].format ? `Preparing ${shareSpecs[target].format.toUpperCase()}…` : chosenTarget === target ? "Selected" : shareSpecs[target].filename}</small></button>)}</div>
    {fallbackTarget && <ShareFallback target={fallbackTarget} />}
    {/* Only the tapped app's native-format download appears — never all formats. */}
    {chosenTarget && chosen && <div className="download-grid" style={{ gridTemplateColumns: "1fr" }}><button disabled={generating || preparing !== null} onClick={() => download(chosen.format, chosen.filename)}>{label(chosen.format, `Download ${chosen.format.toUpperCase()} for ${chosenTarget}`)} <small>{chosen.filename}</small></button></div>}
    {chosenTarget === "Discord" && <div className="discord-send"><h3>Discord direct delivery</h3><p>Posts a native Discord voice message (waveform player, no filename showing) directly to this channel ID through the Musk AI bot. The bot must be in that server with View Channel, Send Messages and Attach Files permission.</p><input className="studio-input" type="text" inputMode="numeric" autoComplete="off" value={discordChannelId} onChange={event => setDiscordChannelId(event.target.value.replace(/[^0-9]/g, ""))} placeholder="Discord channel ID" aria-label="Discord channel ID"/><button className="studio-action-button" disabled={generating || preparing !== null} onClick={sendDiscord}>{discordUpload?.phase === "uploading" || discordUpload?.phase === "processing" ? `Sending… ${discordUpload.percent}%` : label("ogg", "Send to Discord channel")}</button><UploadProgress state={discordUpload} /></div>}
    <div className="social-caption"><h3>Social caption</h3><p>Use the generated voice note with Instagram, Facebook, or X. These platforms do not accept an imported voice note directly.</p><button className="studio-action-button" onClick={() => { navigator.clipboard.writeText(result.text).then(() => setNotice("Caption copied."), () => setNotice("Caption could not be copied. Select and copy the message text instead.")); }}>Copy caption</button></div>
  </div>;
}
/** Platform logos for the send cards (2026-12-30, Musk): each card bears
 *  its own platform colour + logo, blended premium, no ring/heavy glow. */
function ShareAppIcon({ target }: { target: ShareTarget }) {
  if (target === "WhatsApp") return <svg viewBox="0 0 24 24" focusable="false"><path fill="currentColor" d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2Zm5.2 14.2c-.2.6-1.3 1.2-1.8 1.2-.5.1-1 .2-3.4-.7-2.9-1.2-4.7-4.1-4.9-4.3-.1-.2-1.1-1.5-1.1-2.9s.7-2 1-2.3c.2-.3.5-.3.7-.3h.5c.2 0 .4 0 .6.5l.9 2.1c.1.2.1.4 0 .6l-.4.6-.4.5c-.1.1-.3.3-.1.6.2.3.8 1.4 1.8 2.2 1.2 1.1 2.3 1.5 2.6 1.6.3.1.5.1.7-.1l1-1.2c.2-.3.4-.2.7-.1l2.1 1c.3.2.5.3.6.4 0 .1 0 .7-.2 1.2Z"/></svg>;
  if (target === "Telegram") return <svg viewBox="0 0 24 24" focusable="false"><path fill="currentColor" d="M21.9 3.4 2.7 10.8c-.9.4-.9 1.7.1 2l4.8 1.5 1.9 5.7c.3.8 1.3 1 1.9.4l2.6-2.5 4.7 3.5c.7.5 1.7.1 1.9-.7l2.6-16.2c.2-1-.8-1.8-1.7-1.5ZM8.6 13.6l9.7-6.1c.2-.1.4.2.2.3l-8.2 7.4-.3 3.2-1.4-4.8Z"/></svg>;
  if (target === "Signal") return <svg viewBox="0 0 24 24" focusable="false"><path fill="currentColor" d="M12 2a10 10 0 0 0-8.7 15L2 22l5.2-1.3A10 10 0 1 0 12 2Zm0 2a8 8 0 1 1-4.2 14.7l-.4-.2-2.7.7.7-2.6-.3-.4A8 8 0 0 1 12 4Zm-3.4 5.2a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3Zm3.4 0a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3Zm3.4 0a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3Z"/></svg>;
  return <svg viewBox="0 0 24 24" focusable="false"><path fill="currentColor" d="M18.6 5.3A16 16 0 0 0 14.6 4l-.2.4a13 13 0 0 1 3.4 1.7 12.6 12.6 0 0 0-11.6 0A13 13 0 0 1 9.6 4.4L9.4 4a16 16 0 0 0-4 1.3C2.9 9.1 2.2 12.8 2.5 16.5a16 16 0 0 0 4.9 2.5l.4-.6a10 10 0 0 1-1.6-.8l.4-.3a11.5 11.5 0 0 0 10.8 0l.4.3c-.5.3-1 .6-1.6.8l.4.6a16 16 0 0 0 4.9-2.5c.4-4.2-.6-7.9-2.9-11.2ZM8.7 14.6c-1 0-1.7-.9-1.7-1.9s.7-1.9 1.7-1.9 1.8.9 1.7 1.9c0 1-.7 1.9-1.7 1.9Zm6.6 0c-1 0-1.7-.9-1.7-1.9s.7-1.9 1.7-1.9 1.8.9 1.7 1.9c0 1-.7 1.9-1.7 1.9Z"/></svg>;
}
function ShareFallback({ target }: { target: ShareTarget }) {
  const spec = shareSpecs[target];
  const nativeFormat = target === "Signal" ? "AAC .m4a, Signal's voice format" : "Ogg Opus, the native voice format";
  return <div className="share-fallback"><h3>{target} voice message downloaded</h3><p><b>{spec.filename}</b> is {nativeFormat}. This browser could not open the share sheet, so open this page on your phone and tap {target} to send it straight into a chat as a voice message. Attaching the downloaded file by hand can show as an audio attachment in some app versions — the share-sheet route is the native one.</p><div className="share-fallback-links">{spec.url ? <a href={spec.url} target="_blank" rel="noreferrer">Open {target}</a> : <span>Signal has no useful web link for opening a chat.</span>}</div></div>;
}
async function makeWaveform(blob: Blob): Promise<{ waveform: string; durationSecs: number }> {
  const context = new AudioContext();
  try {
    const data = await blob.arrayBuffer(); const decoded = await context.decodeAudioData(data);
    const channel = decoded.getChannelData(0); const samples = Math.min(256, Math.max(1, Math.round(decoded.duration * 10))); const stride = Math.max(1, Math.floor(channel.length / samples));
    const bars = Array.from({ length: samples }, (_, index) => { let peak = 0; for (let sample = index * stride; sample < Math.min(channel.length, (index + 1) * stride); sample++) peak = Math.max(peak, Math.abs(channel[sample])); return Math.max(1, Math.round(peak * 255)); });
    return { waveform: btoa(String.fromCharCode(...bars)), durationSecs: decoded.duration };
  } finally { await context.close(); }
}
