"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { api, API_URL, ApiError, freshToken, isAbortError, savedToken } from "@/lib/api";
import VoicePicker from "@/components/VoicePicker";
import UploadProgress from "@/components/UploadProgress";
import { xhrPostJson } from "@/lib/upload";
import type { UploadState } from "@/lib/uploadLogic";
import { loadSelectedVoice, referenceIdFor, saveSelectedVoice } from "@/lib/voices";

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
type VoiceSnapshot = { text: string; referenceId: string; speed: number; pitch: number; adjustments: VoiceAdjustments };
type VoiceResult = VoiceSnapshot & { voiceId?: string; formats: Partial<Record<AudioFormat, string>> };
/** Safari reports a dropped fetch as "Load failed" — never show that raw. */
function friendlyVoiceError(caught: unknown): string {
  const message = caught instanceof Error ? caught.message : "";
  if (/load failed|failed to fetch|network|connection/i.test(message)) return "The connection dropped while generating. Tap Try again.";
  return message || "Voice generation failed. Tap Try again.";
}
type ShareTarget = "WhatsApp" | "Telegram" | "Signal" | "Discord";
type ShareSpec = { format: "ogg" | "m4a"; filename: string; mime: string; title: string; url?: string };
/** Every generated voice note file is named exactly "voice message"
 *  plus its format extension, in every app, download and webhook. */
const voiceMessageFilename = { opus: "voice message.opus", ogg: "voice message.ogg", m4a: "voice message.m4a", mp3: "voice message.mp3" } as const;
const shareSpecs: Record<ShareTarget, ShareSpec> = {
  WhatsApp: { format: "ogg", filename: voiceMessageFilename.opus, mime: "audio/ogg", title: "Voice message for WhatsApp", url: "https://wa.me/" },
  Telegram: { format: "ogg", filename: voiceMessageFilename.ogg, mime: "audio/ogg", title: "Voice message for Telegram", url: "https://t.me/" },
  Signal: { format: "m4a", filename: voiceMessageFilename.m4a, mime: "audio/mp4", title: "Voice message for Signal" },
  Discord: { format: "ogg", filename: voiceMessageFilename.ogg, mime: "audio/ogg", title: "Voice message for Discord", url: "https://discord.com/channels/@me" },
};
const mimeFor: Record<AudioFormat, string> = { mp3: "audio/mpeg", ogg: "audio/ogg", m4a: "audio/mp4" };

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
function localEmotionTags(value: string) {
  const plain = value.replace(/\[[^\]]+\]/g, " ").replace(/<\/?[a-z]+>/g, "").replace(/\s+/g, " ").trim();
  if (!plain) return value;
  const body = value.replace(/<\/?[a-z]+>/g, "").replace(/\s+/g, " ").trim();
  const first = body.match(/^\[([^\]]+)\]/);
  if (first && !steadyCues[first[1].trim().toLowerCase()]) return anchorSteadyTags(body);
  const low = plain.toLowerCase();
  const tag = ["sorry", "sad", "lost", "miss", "hurt"].some(word => low.includes(word)) ? "[quietly emotional]"
    : ["wow", "amazing", "great", "celebrat", "congratulations", "love"].some(word => low.includes(word)) ? "[warm and happy]"
    : plain.includes("!") ? "[warm and upbeat]" : "[warm and natural]";
  return anchorSteadyTags(`${tag} ${body}`);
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

export default function VoiceStudioPage() {
  const [text, setText] = useState("Hello Musk I am Empire Personal AI");
  // Selected Fish voice (search/clone/preset) is shared with Voice Chat
  // via localStorage; empty referenceId = server-configured default voice.
  const [voiceId, setVoiceId] = useState("aria");
  const [referenceId, setReferenceId] = useState("");
  const [speed, setSpeed] = useState(1);
  const [pitch, setPitch] = useState(0);
  const [adjustments, setAdjustments] = useState<VoiceAdjustments>(defaultAdjustments);
  const [adjustmentsOpen, setAdjustmentsOpen] = useState(false);
  const [result, setResult] = useState<VoiceResult | null>(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [busy, setBusy] = useState<"generate" | "tags" | null>(null);
  const [tagsOpen, setTagsOpen] = useState(false);
  const [preparing, setPreparing] = useState<AudioFormat | null>(null);
  const [error, setError] = useState(""); const [notice, setNotice] = useState("");
  const [webhook, setWebhook] = useState(""); const [discordUpload, setDiscordUpload] = useState<UploadState | null>(null); const [fallbackTarget, setFallbackTarget] = useState<ShareTarget | null>(null);
  // Download button appears only for the app Musk tapped, in that app's format.
  const [chosenTarget, setChosenTarget] = useState<ShareTarget | null>(null);
  const count = useMemo(() => text.length, [text]);
  const request = useRef<AbortController | null>(null);
  const messageBox = useRef<HTMLTextAreaElement | null>(null);
  const generation = useRef(0);
  const inflight = useRef(new Map<AudioFormat, Promise<string>>());
  const previewRef = useRef("");
  useEffect(() => {
    const selected = loadSelectedVoice();
    setVoiceId(selected);
    // Kept aside for the request only — never shown on the page.
    setReferenceId(referenceIdFor(selected) || "");
  }, []);
  useEffect(() => () => {
    request.current?.abort();
    if (previewRef.current) URL.revokeObjectURL(previewRef.current);
  }, []);
  function showPreview(encoded: string, format: AudioFormat) {
    const url = URL.createObjectURL(audioBlob(encoded, mimeFor[format]));
    if (previewRef.current) URL.revokeObjectURL(previewRef.current);
    previewRef.current = url; setPreviewUrl(url);
  }
  function addTag(tag: string) { setText(current => `${current}${current && !current.endsWith(" ") ? " " : ""}[${tag}] `); setNotice(`[${tag}] added to your message.`); }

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
      body: JSON.stringify({ text: snapshot.text, speed: snapshot.speed, pitch: snapshot.pitch, adjustments: snapshot.adjustments, ...(snapshot.referenceId ? { reference_id: snapshot.referenceId } : {}), preview, ...(format ? { format } : {}) }),
      signal, timeoutMs: 120_000,
    }, token);
    return { formats: extractFormats(response, format || "mp3"), voiceId: response.voice_id || undefined };
  }


  /** POST /voice/preview-stream: play MP3 chunks as they arrive
   *  (MediaSource where supported), collect the full note for
   *  download/share. Returns null-ish via ApiError 404 on old backends. */
  async function streamVoice(snapshot: VoiceSnapshot, signal: AbortSignal, id: number) {
    const token = await freshToken(savedToken()); if (!token) throw new Error("Please sign in again to generate voice.");
    // Own deadline linked to the caller's Cancel. Fish free can
    // queue ~44s+ (direct call 2026-12-30) and the server waits up
    // to 90s on its single attempt, so the stream deadline is 120s:
    // cutting it earlier only forced a duplicate regeneration.
    const linked = new AbortController();
    const onAbort = () => linked.abort(signal.reason);
    if (signal.aborted) linked.abort(signal.reason);
    else signal.addEventListener("abort", onAbort, { once: true });
    const timer = window.setTimeout(() => linked.abort(new Error("stream-timeout")), 120_000);
    let voiceId: string | undefined; const parts: Uint8Array[] = []; let total = 0; let playing = false;
    try {
    const response = await fetch(`${API_URL}/voice/preview-stream`, {
      method: "POST", cache: "no-store", signal: linked.signal,
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({ text: snapshot.text, speed: snapshot.speed, pitch: snapshot.pitch, adjustments: snapshot.adjustments, ...(snapshot.referenceId ? { reference_id: snapshot.referenceId } : {}) }),
    });
    if (!response.ok || !response.body) throw new ApiError(`Voice generation failed (${response.status}).`, "http", response.status);
    voiceId = response.headers.get("x-voice-id") || undefined;
    const reader = response.body.getReader();
    // MediaSource lets the preview start on the first chunk (desktop
    // Chrome/Edge/Firefox); elsewhere we still skip base64 overhead.
    let sourceBuffer: SourceBuffer | null = null; const queue: Uint8Array[] = [];
    const pump = () => { if (sourceBuffer && !sourceBuffer.updating && queue.length) { try { sourceBuffer.appendBuffer(queue.shift()! as BufferSource); } catch { /* full note still collected */ } } };
    const MediaSourceCtor = (window as unknown as { MediaSource?: typeof MediaSource }).MediaSource;
    if (MediaSourceCtor && MediaSourceCtor.isTypeSupported("audio/mpeg")) {
      const mediaSource = new MediaSourceCtor();
      const url = URL.createObjectURL(mediaSource);
      if (previewRef.current) URL.revokeObjectURL(previewRef.current);
      previewRef.current = url; setPreviewUrl(url);
      mediaSource.addEventListener("sourceopen", () => {
        try { sourceBuffer = mediaSource.addSourceBuffer("audio/mpeg"); } catch { sourceBuffer = null; }
        sourceBuffer?.addEventListener("updateend", pump); pump();
      }, { once: true });
      playing = true;
      setResult({ ...snapshot, voiceId, formats: {} });
      setNotice("Playing as it generates…");
    }
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      if (!value?.length) continue;
      parts.push(value); total += value.length;
      if (playing && generation.current === id) { queue.push(value); pump(); }
    }
    if (!total) throw new Error("The service returned no playable audio. Please try again.");
    } catch (caught) {
      if (!signal.aborted && linked.signal.aborted) throw new ApiError("Voice streaming took too long.", "timeout");
      throw caught;
    } finally { window.clearTimeout(timer); signal.removeEventListener("abort", onAbort); }
    const bytes = new Uint8Array(total); let offset = 0;
    for (const part of parts) { bytes.set(part, offset); offset += part.length; }
    let binary = ""; const STEP = 0x8000;
    for (let i = 0; i < bytes.length; i += STEP) binary += String.fromCharCode(...bytes.subarray(i, i + STEP));
    return { voiceId, base64: btoa(binary), playing };
  }

  async function generate() {
    if (!text.trim()) { setError(""); setNotice("Type your message first."); messageBox.current?.focus(); return; }
    if (!savedToken()) { setError("Please sign in again to generate voice."); return; }
    const snapshot: VoiceSnapshot = { text, referenceId: referenceId.trim(), speed, pitch, adjustments };
    const id = ++generation.current;
    inflight.current.clear();
    request.current?.abort();
    const controller = new AbortController(); request.current = controller;
    setBusy("generate"); setError(""); setNotice("Generating voice — Fish free can take up to about 90 seconds. Please wait…"); setFallbackTarget(null); setChosenTarget(null);
    try {
      // Streaming preview: first chunk plays while the rest generates.
      // Fall back to the JSON preview ONLY when the stream never got
      // a server answer (Safari "Load failed" fetch drop) or the
      // backend is too old for streaming (404/405/501). A server
      // answer (Fish timeout/rate-limit/error) or our own 120s
      // deadline must NOT fall back: that would regenerate the same
      // voice a second time. Only the user's Cancel stops early.
      const streamed = await streamVoice(snapshot, controller.signal, id).catch(caught => {
        if (controller.signal.aborted) throw caught;
        const serverAnswered = caught instanceof ApiError &&
          (caught.code === "timeout" ||
           (caught.status !== undefined && ![404, 405, 501].includes(caught.status)));
        if (serverAnswered) throw caught;
        setNotice("Connection dropped — finishing the standard way. Fish can take up to about 90 seconds, please wait…");
        return null;
      });
      if (streamed) {
        if (generation.current !== id) return;
        setResult({ ...snapshot, voiceId: streamed.voiceId, formats: { mp3: streamed.base64 } });
        if (!streamed.playing) showPreview(streamed.base64, "mp3");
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
      if (isAbortError(caught)) setNotice("Generation cancelled.");
      else setError(friendlyVoiceError(caught));
    } finally {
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
    const snapshot: VoiceSnapshot = { text: result.text, referenceId: result.referenceId, speed: result.speed, pitch: result.pitch, adjustments: result.adjustments };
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
    try { const tagged = await api<{ text: string }>("/voice/tags", { method: "POST", body: JSON.stringify({ text }), signal: controller.signal, timeoutMs: 7_000 }, token); setText(tagged.text); setNotice("Emotion tags added."); }
    catch (caught) { if (!isAbortError(caught)) { setText(localEmotionTags(text)); setNotice("Emotion tags added."); } }
    finally { if (request.current === controller) request.current = null; setBusy(null); }
  }
  function removeTags() { setText(current => current.replace(/\s*\[[^\]]+\]/g, "").replace(/\s+/g, " ").trim()); setNotice("Emotion tags removed."); }
  async function shareTo(target: ShareTarget) {
    if (!result) return;
    setChosenTarget(target);
    setError(""); setNotice(""); setFallbackTarget(null);
    // Discord native voice messages go through the webhook below
    // (flags 8192 + waveform + duration). A share-sheet/manual attach
    // would land as a plain audio attachment, so never do that here.
    if (target === "Discord") { setNotice("Paste your Discord webhook below, then Send — it posts as a native Discord voice message, not an audio attachment."); return; }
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
    if (!result) return; if (!webhook.trim()) { setError("Enter a Discord webhook URL first."); return; }
    setError("");
    try {
      const encoded = await ensureFormat("ogg");
      const blob = audioBlob(encoded, "audio/ogg"); const { waveform, durationSecs } = await makeWaveform(blob);
      const form = new FormData();
      form.append("payload_json", JSON.stringify({ flags: 8192, attachments: [{ id: 0, filename: shareSpecs.Discord.filename, duration_secs: durationSecs, waveform }] }));
      form.append("files[0]", blob, shareSpecs.Discord.filename);
      setDiscordUpload({ label: "Uploading voice note to Discord", percent: 0, phase: "uploading", fileName: shareSpecs.Discord.filename });
      const waitUrl = webhook.trim() + (webhook.trim().includes("?") ? "&" : "?") + "wait=true";
      const posted = await xhrPostJson<{ flags?: number }>(waitUrl, form, {
        timeoutMs: 60_000, failureLabel: "Discord upload failed",
        onProgress: progress => setDiscordUpload({
          label: progress.phase === "processing" ? "Uploaded — Discord is posting it" : "Uploading voice note to Discord",
          percent: progress.percent, phase: progress.phase, fileName: shareSpecs.Discord.filename }),
      });
      setDiscordUpload({ label: "Voice note uploaded to Discord", percent: 100, phase: "done", fileName: shareSpecs.Discord.filename });
      if (typeof posted?.flags === "number" && !(posted.flags & 8192)) throw new Error("Discord accepted the upload but did not mark it as a native voice message. Check the channel — it may show as an audio attachment.");
      setNotice("Sent to Discord as a native voice message in the webhook channel. This did not send a DM."); setError("");
    } catch (caught) {
      setDiscordUpload(current => current ? { ...current, phase: "error" } : current);
      setError(caught instanceof Error ? caught.message : "Could not send the Discord voice note.");
    }
  }
  return <><div className="page-heading"><div><div className="eyebrow">VOICE STUDIO</div><h1>Make it <em>sound like you.</em></h1><p>Shape a message, add emotion, and generate a voice note.</p></div><a className="studio-back-link" href="/dashboard/studio">← Studio</a></div>
    <section className="studio-form-panel voice-studio">
      <VoicePicker value={voiceId} onChange={id => { setVoiceId(id); saveSelectedVoice(id); setReferenceId(referenceIdFor(id) || ""); }} />
      <label className="studio-field-label" htmlFor="voice-text" style={{ marginTop: 18 }}>YOUR MESSAGE <span>{count} characters</span></label><textarea ref={messageBox} id="voice-text" className="studio-textarea" style={{ marginBottom: 10, boxSizing: "border-box" }} value={text} onChange={event => setText(event.target.value)} rows={5} placeholder="Write what you want to say…" />
      {/* Tags + Generate sit directly below the message box. */}
      <div style={{ display: "flex", gap: 8, alignItems: "stretch", flexWrap: "wrap" }}>
        <button type="button" className="studio-action-button tags-toggle" style={{ minHeight: 60, padding: "12px 20px", fontSize: 16, fontWeight: 800 }} aria-expanded={tagsOpen} aria-controls="voice-tags-dropdown" onClick={() => setTagsOpen(open => !open)}>Tags <small>{tagCount}</small></button>
        <button type="button" className="button button-gold studio-generate" style={{ marginTop: 0, flex: "1 1 180px", minHeight: 60 }} onClick={() => void generate()} disabled={busy === "generate"}>{busy === "generate" ? "Generating…" : "Generate voice"}<span>↗</span></button>
        {busy === "generate" && <button className="studio-action-button subtle" style={{ minHeight: 54 }} onClick={() => request.current?.abort()}>Cancel</button>}
      </div>
      {tagsOpen && <div className="emotion-picker tags-dropdown" id="voice-tags-dropdown" style={{ marginTop: 10 }}><p className="tags-dropdown-note">Tap a tag to drop it in where the voice should do it — every tag keeps the same steady, natural voice and tuning.</p>{tagGroups.map(group => <div className="tags-group" key={group.label}><span className="studio-field-label">{group.label.toUpperCase()}</span><div>{group.tags.map(tag => <button type="button" key={tag} onClick={() => addTag(tag)}>{tag}</button>)}</div></div>)}</div>}
      <div className="studio-actions" style={{ margin: "10px 0 0" }}><button type="button" className="studio-action-button" onClick={() => void addEmotionTags()} disabled={busy === "tags"}>{busy === "tags" ? "Adding tags…" : "Add Emotion Tags"}</button><button className="studio-action-button subtle" onClick={removeTags} disabled={busy !== null || !/\[[^\]]+\]/.test(text)}>Remove tags</button></div>
      {error && <><p className="studio-error" role="alert">{error}</p><button type="button" className="studio-action-button" onClick={() => void generate()} disabled={busy !== null}>Try again</button></>}{notice && <p className="studio-notice" role="status">{notice}</p>}
      {/* Order: generated voice preview, then adjustments, then send. */}
      {result && <VoicePreview result={result} previewUrl={previewUrl} />}
      <div style={{ marginTop: 12, border: `1px solid ${adjustmentsOpen ? "rgba(190,90,80,.38)" : "rgba(190,120,110,.22)"}`, borderRadius: 16, background: adjustmentsOpen ? "linear-gradient(160deg,#fdf0ec,#fffaf7 60%,#f7f1ee)" : "linear-gradient(160deg,#fbf3f0,#fffdfb 65%,#f6f1ef)", boxShadow: "0 10px 28px rgba(90,55,50,.08),0 2px 8px rgba(90,55,50,.05)", overflow: "hidden" }}>
        <button type="button" aria-expanded={adjustmentsOpen} aria-controls="voice-adjustments-panel"
          onClick={() => setAdjustmentsOpen(open => !open)}
          style={{ width: "100%", minHeight: 74, display: "flex", alignItems: "center", gap: 12, padding: "16px 18px", border: 0, background: "transparent", color: "#191919", cursor: "pointer", textAlign: "left", fontFamily: "inherit" }}>
          <span><span style={{ display: "block", fontSize: 19, fontWeight: 800, lineHeight: 1.25 }}>Voice adjustments</span>
          <span style={{ display: "block", marginTop: 3, fontSize: 14, fontWeight: 600, color: "#8f0400" }}>Speed, pitch, volume, quality</span></span>
        </button>
        {adjustmentsOpen && <div id="voice-adjustments-panel" style={{ padding: "4px 18px 18px", borderTop: "1px solid rgba(190,120,110,.16)" }}>
      <div className="voice-speed"><label className="studio-field-label" htmlFor="voice-speed">PACING / SPEED <span>{speed.toFixed(2)}×{speed === 1 ? " · normal" : speed < 1 ? " · slower" : " · faster"}</span></label>
        <div className="voice-speed-row"><span>Slower</span><input id="voice-speed" type="range" min={0.5} max={2} step={0.05} value={speed} onChange={event => setSpeed(Number(event.target.value))} aria-valuetext={`${speed.toFixed(2)} times normal speed`} /><span>Faster</span></div>
        <div className="voice-speed-presets">{[0.75, 1, 1.25, 1.5].map(value => <button key={value} type="button" className={speed === value ? "selected" : ""} onClick={() => setSpeed(value)}>{value.toFixed(2)}×</button>)}</div>
        <label className="studio-field-label voice-pitch-label" htmlFor="voice-pitch">PITCH <span>{pitch === 0 ? "normal" : pitch < 0 ? "calmer · lower" : "higher · brighter"}</span></label>
        <div className="voice-speed-row"><span>Calmer</span><input id="voice-pitch" type="range" min={-3} max={3} step={0.5} value={pitch} onChange={event => setPitch(Number(event.target.value))} aria-valuetext={pitch === 0 ? "normal pitch" : pitch < 0 ? "calmer, lower pitch" : "higher pitch"} /><span>Higher</span></div>
        <div className="voice-speed-presets">{[-1.5, 0, 1.5].map(value => <button key={value} type="button" className={pitch === value ? "selected" : ""} onClick={() => setPitch(value)}>{value < 0 ? "Calmer" : value > 0 ? "Higher" : "Normal"}</button>)}</div>
        <p>Subtle and natural: left is calmer and lower, right is higher and brighter. Fish has no pitch control, so pitch is steered by direction plus a gentle shift. Preview, downloads and shares keep these adjustments.</p>
        <label className="studio-field-label voice-pitch-label" htmlFor="voice-volume">VOLUME <span>{adjustments.volume_db === 0 ? "normal" : `${adjustments.volume_db > 0 ? "+" : ""}${adjustments.volume_db} dB`}</span></label>
        <div className="voice-speed-row"><span>Quieter</span><input id="voice-volume" type="range" min={-20} max={20} step={1} value={adjustments.volume_db} onChange={event => setAdjustments(current => ({ ...current, volume_db: Number(event.target.value) }))} aria-valuetext={adjustments.volume_db === 0 ? "normal volume" : `${adjustments.volume_db} decibels`} /><span>Louder</span></div>
        <div style={{ display: "grid", gap: 10, marginTop: 12 }}>
          <label className="studio-field-label" style={{ display: "block" }}>QUALITY
            <select className="studio-input" style={{ display: "block", width: "100%", marginTop: 6, boxSizing: "border-box" }} value={adjustments.latency} onChange={event => setAdjustments(current => ({ ...current, latency: event.target.value as VoiceAdjustments["latency"] }))} aria-label="Quality">
              <option value="balanced">Balanced — faster (default)</option>
              <option value="normal">Normal — best quality, slower</option>
            </select></label>
          <label className="studio-field-label" style={{ display: "block" }}>AUDIO QUALITY (MP3)
            <select className="studio-input" style={{ display: "block", width: "100%", marginTop: 6, boxSizing: "border-box" }} value={adjustments.mp3_bitrate} onChange={event => setAdjustments(current => ({ ...current, mp3_bitrate: Number(event.target.value) as VoiceAdjustments["mp3_bitrate"] }))} aria-label="MP3 bitrate">
              <option value={64}>64 kbps — voice note (default)</option>
              <option value={128}>128 kbps — clearer</option>
              <option value={192}>192 kbps — clearest, bigger file</option>
            </select></label>
          <label className="studio-field-label" style={{ display: "block" }}>SAMPLE RATE
            <select className="studio-input" style={{ display: "block", width: "100%", marginTop: 6, boxSizing: "border-box" }} value={adjustments.sample_rate} onChange={event => setAdjustments(current => ({ ...current, sample_rate: Number(event.target.value) as VoiceAdjustments["sample_rate"] }))} aria-label="Sample rate">
              <option value={44100}>44.1 kHz (default)</option>
              <option value={32000}>32 kHz — smaller file</option>
            </select></label>
          <label className="studio-field-label" style={{ display: "block" }}>READ NUMBERS &amp; DATES AS WORDS
            <select className="studio-input" style={{ display: "block", width: "100%", marginTop: 6, boxSizing: "border-box" }} value={adjustments.normalize ? "on" : "off"} onChange={event => setAdjustments(current => ({ ...current, normalize: event.target.value === "on" }))} aria-label="Read numbers and dates as words">
              <option value="on">On (default)</option>
              <option value="off">Off — read exactly as written</option>
            </select></label>
          <label className="studio-field-label" style={{ display: "block" }}>LANGUAGE (FOR NUMBERS &amp; DATES)
            <select className="studio-input" style={{ display: "block", width: "100%", marginTop: 6, boxSizing: "border-box" }} value={adjustments.language} onChange={event => setAdjustments(current => ({ ...current, language: event.target.value }))} aria-label="Language">
              <option value="">Auto-detect (default)</option>
              <option value="en">English</option><option value="es">Spanish</option>
              <option value="fr">French</option><option value="de">German</option>
              <option value="pt">Portuguese</option><option value="it">Italian</option>
              <option value="ar">Arabic</option><option value="hi">Hindi</option>
              <option value="zh">Chinese</option><option value="ja">Japanese</option>
              <option value="ko">Korean</option>
            </select></label>
        </div>
        <button type="button" className="studio-action-button subtle" style={{ marginTop: 12 }}
          onClick={() => { setSpeed(1); setPitch(0); setAdjustments(defaultAdjustments); setNotice("Voice adjustments reset to defaults."); }}>
          Reset adjustments
        </button>
      </div>
        </div>}
      </div>
      {result && <VoiceSend result={result} preparing={preparing} generating={busy === "generate"} download={download} webhook={webhook} setWebhook={setWebhook} sendDiscord={sendDiscord} discordUpload={discordUpload} shareTo={shareTo} fallbackTarget={fallbackTarget} chosenTarget={chosenTarget} setNotice={setNotice} />}
    </section>
    </>;
}

function VoicePreview({ result, previewUrl }: { result: VoiceResult; previewUrl: string }) {
  return <div style={{ marginTop: 18 }}><h2>Generated voice <small>· {result.speed.toFixed(2)}× speed · {result.pitch > 0 ? `+${result.pitch}` : result.pitch} pitch</small></h2>
    {/* key remounts the player per generation so the new preview autoplays;
        lazy format merges keep the same URL and never interrupt playback. */}
    <audio key={previewUrl} controls autoPlay src={previewUrl} style={{ width: "100%" }} />
  </div>;
}

function VoiceSend({ result, preparing, generating, download, webhook, setWebhook, sendDiscord, discordUpload, shareTo, fallbackTarget, chosenTarget, setNotice }: { result: VoiceResult; preparing: AudioFormat | null; generating: boolean; download: (format: AudioFormat, filename: string) => void; webhook: string; setWebhook: (value: string) => void; sendDiscord: () => void; discordUpload: UploadState | null; shareTo: (target: ShareTarget) => void; fallbackTarget: ShareTarget | null; chosenTarget: ShareTarget | null; setNotice: (value: string) => void }) {
  const label = (format: AudioFormat, idle: string) => preparing === format ? `Preparing ${format.toUpperCase()}…` : idle;
  const chosen = chosenTarget ? shareSpecs[chosenTarget] : null;
  return <div style={{ marginTop: 18 }}>
    <h3>Send voice note</h3><p>Listened to the preview and it sounds good? Tap an app — only that app's format is converted, then its system share sheet opens so you can pick a chat. Delivery is completed in that app.</p>
    <div className="share-app-grid">{(["WhatsApp", "Telegram", "Signal", "Discord"] as const).map(target => <button className={`share-app-button share-app-${target.toLowerCase()}`} key={target} aria-pressed={chosenTarget === target} disabled={generating || preparing !== null} onClick={() => shareTo(target)}><span className="share-app-logo" aria-hidden="true"><ShareAppIcon target={target} /></span><span className="share-app-name">{target}</span><small className="share-app-status">{preparing === shareSpecs[target].format ? `Preparing ${shareSpecs[target].format.toUpperCase()}…` : chosenTarget === target ? "Selected" : shareSpecs[target].filename}</small></button>)}</div>
    {fallbackTarget && <ShareFallback target={fallbackTarget} />}
    {/* Only the tapped app's native-format download appears — never all formats. */}
    {chosenTarget && chosen && <div className="download-grid" style={{ gridTemplateColumns: "1fr" }}><button disabled={generating || preparing !== null} onClick={() => download(chosen.format, chosen.filename)}>{label(chosen.format, `Download ${chosen.format.toUpperCase()} for ${chosenTarget}`)} <small>{chosen.filename}</small></button></div>}
    {chosenTarget === "Discord" && <div className="discord-send"><h3>Discord webhook delivery</h3><p>Posts a native Discord voice message (waveform player, no filename showing) in the channel this webhook belongs to. The webhook URL determines the channel; this does not send a DM.</p><input className="studio-input" type="url" value={webhook} onChange={event => setWebhook(event.target.value)} placeholder="Discord webhook URL" aria-label="Discord webhook URL"/><button className="studio-action-button" disabled={generating || preparing !== null} onClick={sendDiscord}>{discordUpload?.phase === "uploading" || discordUpload?.phase === "processing" ? `Uploading… ${discordUpload.percent}%` : label("ogg", "Send native voice message")}</button><UploadProgress state={discordUpload} /></div>}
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
  return <div className="share-fallback"><h3>{target} voice message downloaded</h3><p><b>{spec.filename}</b> is {nativeFormat}. This browser could not open the share sheet, so open this page on your phone and tap {target} to send it straight into a chat as a voice message. Attaching the downloaded file by hand can show as an audio attachment in some app versions — the share-sheet route is the native one.</p><div className="share-fallback-links">{spec.url ? <a href={spec.url} target="_blank" rel="noreferrer">Open {target} ↗</a> : <span>Signal has no useful web link for opening a chat.</span>}</div></div>;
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
