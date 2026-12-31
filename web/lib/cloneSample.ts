/**
 * Clone-voice sample preparation.
 *
 * Fish Audio only accepts audio samples (wav/mp3/m4a/opus), but people
 * naturally pick a phone video (.mov from iPhone, .mp4, .m4v, .webm).
 * Rejecting that with HTTP 422 was the bug in the screenshot: an
 * 8.68 MB .mov uploaded to 100% and then failed. So video files are
 * decoded in the browser with WebAudio (decodeAudioData reads the
 * audio track), downmixed to mono, trimmed/resampled, encoded as a
 * 16-bit PCM WAV, and only that WAV is uploaded to /voices/clone.
 * iPhone Safari cannot decode some .mov audio tracks, so when
 * in-browser extraction fails the original video (<=64 MB) uploads
 * instead and the server extracts the audio with ffmpeg before
 * Fish — the raw video never reaches Fish either way.
 * Pure helpers (classification, mono mix, resample, trim, WAV encode)
 * are unit-tested in Node with synthetic buffers; only
 * extractAudioFromVideo touches browser APIs.
 */

export const CLONE_AUDIO_EXTS = ["wav", "mp3", "m4a", "opus"] as const;
export const CLONE_VIDEO_EXTS = ["mov", "mp4", "m4v", "webm"] as const;
/** accept="" for the clone file picker: audio + video containers. */
export const CLONE_ACCEPT =
  ".wav,.mp3,.m4a,.opus,.mov,.mp4,.m4v,.webm,audio/*,video/quicktime,video/mp4,video/webm";
/** Fish clones best from 10-30s; longer samples are trimmed to the
 *  clearest 30s window instead of being rejected. */
export const CLONE_MAX_SECONDS = 30;
export const CLONE_TARGET_SAMPLE_RATE = 24_000;
/** Direct audio uploads keep the server's 15 MB cap; videos only need
 *  their audio track, so allow bigger containers but bound decode
 *  memory on phones. */
export const CLONE_AUDIO_MAX_BYTES = 15 * 1024 * 1024;
export const CLONE_VIDEO_MAX_BYTES = 64 * 1024 * 1024;

export type CloneSampleKind = "audio" | "video" | "unsupported";

function extensionOf(name: string): string {
  const match = /\.([a-z0-9]+)$/i.exec((name || "").trim());
  return match ? match[1].toLowerCase() : "";
}

/** Classify by extension first (iOS .mov often reports video/quicktime,
 *  .m4a reports audio/mp4 — extension disambiguates), then MIME. */
export function cloneSampleKind(
  file: { name: string; type?: string },
): CloneSampleKind {
  const ext = extensionOf(file.name);
  if ((CLONE_AUDIO_EXTS as readonly string[]).includes(ext)) return "audio";
  if ((CLONE_VIDEO_EXTS as readonly string[]).includes(ext)) return "video";
  const mime = (file.type || "").split(";")[0].trim().toLowerCase();
  if (mime.startsWith("video/")) return "video";
  if (["audio/wav", "audio/x-wav", "audio/mpeg", "audio/mp3",
    "audio/mp4", "audio/x-m4a", "audio/opus", "audio/ogg"].includes(mime)) {
    return "audio";
  }
  return "unsupported";
}

export function isVideoCloneSample(file: { name: string; type?: string }): boolean {
  return cloneSampleKind(file) === "video";
}

/** Downmix interleaved channel data to mono (average, peak-safe). */
export function downmixToMono(channels: Float32Array[]): Float32Array {
  if (!channels.length) return new Float32Array(0);
  if (channels.length === 1) return channels[0].slice();
  const length = Math.min(...channels.map(channel => channel.length));
  const mono = new Float32Array(length);
  for (let i = 0; i < length; i++) {
    let sum = 0;
    for (const channel of channels) sum += channel[i];
    mono[i] = sum / channels.length;
  }
  return mono;
}

/** Linear-interpolation resample (decodeAudioData usually resamples
 *  for us; this covers contexts that decode at the file's rate). */
export function resampleMono(
  samples: Float32Array, fromRate: number, toRate: number,
): Float32Array {
  if (!samples.length || fromRate === toRate) return samples.slice();
  const outLength = Math.max(1, Math.round(samples.length * toRate / fromRate));
  const out = new Float32Array(outLength);
  const ratio = fromRate / toRate;
  for (let i = 0; i < outLength; i++) {
    const pos = i * ratio;
    const index = Math.floor(pos);
    const frac = pos - index;
    const a = samples[Math.min(index, samples.length - 1)];
    const b = samples[Math.min(index + 1, samples.length - 1)];
    out[i] = a + (b - a) * frac;
  }
  return out;
}

/**
 * Trim to at most maxSeconds: if the clip is longer, keep the
 * highest-energy window (the part where the speaker is actually
 * talking, not a silent intro); then trim near-silence at the edges
 * of the kept window, keeping a small pad so words aren't clipped.
 */
export function trimCloneSamples(
  samples: Float32Array, sampleRate: number,
  maxSeconds = CLONE_MAX_SECONDS,
): Float32Array {
  if (!samples.length || sampleRate <= 0) return samples.slice();
  const maxSamples = Math.floor(maxSeconds * sampleRate);
  let start = 0;
  let end = samples.length;
  if (samples.length > maxSamples) {
    // Scan candidate windows every 0.5s by RMS energy.
    const hop = Math.max(1, Math.floor(sampleRate / 2));
    let bestStart = 0;
    let bestEnergy = -1;
    for (let s = 0; s + maxSamples <= samples.length; s += hop) {
      let energy = 0;
      for (let i = s; i < s + maxSamples; i += 16) {
        energy += samples[i] * samples[i];
      }
      if (energy > bestEnergy) { bestEnergy = energy; bestStart = s; }
    }
    start = bestStart;
    end = bestStart + maxSamples;
  }
  // Edge silence trim inside the window (threshold ~ -45 dBFS).
  const threshold = 0.0056;
  const pad = Math.floor(sampleRate * 0.15);
  let first = start;
  while (first < end && Math.abs(samples[first]) < threshold) first++;
  let last = end;
  while (last > first && Math.abs(samples[last - 1]) < threshold) last--;
  if (first >= last) return samples.slice(start, end); // all quiet: keep as-is, caller checks peak
  return samples.slice(Math.max(start, first - pad), Math.min(end, last + pad));
}

export function peakLevel(samples: Float32Array): number {
  let peak = 0;
  for (const value of samples) peak = Math.max(peak, Math.abs(value));
  return peak;
}

/** Normalize quiet phone audio toward -1 dBFS; never amplify noise
 *  floors into clipping (cap gain, leave loud clips untouched). */
export function normalizePeak(samples: Float32Array, target = 0.89): Float32Array {
  const peak = peakLevel(samples);
  if (peak <= 0 || peak >= target) return samples.slice();
  const gain = Math.min(target / peak, 8);
  const out = new Float32Array(samples.length);
  for (let i = 0; i < samples.length; i++) {
    out[i] = Math.max(-1, Math.min(1, samples[i] * gain));
  }
  return out;
}

/** Encode mono Float32 samples as a 16-bit PCM WAV (RIFF) blob part. */
export function encodeWavPcm16(
  samples: Float32Array, sampleRate: number,
): Uint8Array {
  const bytesPerSample = 2;
  const dataLength = samples.length * bytesPerSample;
  const buffer = new ArrayBuffer(44 + dataLength);
  const view = new DataView(buffer);
  const writeAscii = (offset: number, text: string) => {
    for (let i = 0; i < text.length; i++) view.setUint8(offset + i, text.charCodeAt(i));
  };
  writeAscii(0, "RIFF");
  view.setUint32(4, 36 + dataLength, true);
  writeAscii(8, "WAVE");
  writeAscii(12, "fmt ");
  view.setUint32(16, 16, true); // PCM fmt chunk size
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * bytesPerSample, true); // byte rate
  view.setUint16(32, bytesPerSample, true); // block align
  view.setUint16(34, 16, true); // bits per sample
  writeAscii(36, "data");
  view.setUint32(40, dataLength, true);
  for (let i = 0; i < samples.length; i++) {
    const clamped = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(44 + i * 2, Math.round(clamped * 0x7fff), true);
  }
  return new Uint8Array(buffer);
}

export type PreparedCloneSample = {
  file: File;
  extracted: boolean;
  /** True when this browser could not decode the video, so the
   *  original video uploads and the server extracts its audio. */
  serverExtraction?: boolean;
  /** Seconds of audio actually uploaded (extracted path only). */
  durationSeconds?: number;
};

export type CloneExtractStage = "reading" | "decoding" | "encoding";

/**
 * Prepare the file that actually uploads: audio passes through
 * unchanged; video is decoded in-browser and re-encoded as WAV.
 * When this browser cannot decode the video's audio track (the
 * iPhone Safari .mov failure), the original video uploads instead
 * and the server extracts its audio — never a dead-end error, and
 * the raw video still never reaches Fish.
 */
export async function prepareCloneSample(
  file: File,
  onStage?: (stage: CloneExtractStage) => void,
): Promise<PreparedCloneSample> {
  const kind = cloneSampleKind(file);
  if (kind === "unsupported") {
    throw new Error(
      "Choose a wav, mp3, m4a or opus audio sample — or a mov, mp4, " +
      "m4v or webm video and the audio will be extracted here.");
  }
  if (kind === "audio") {
    if (file.size > CLONE_AUDIO_MAX_BYTES) {
      throw new Error("Voice sample is too large (15 MB maximum). " +
        "Trim it to 10–30 seconds of one clear speaker.");
    }
    return { file, extracted: false };
  }
  if (file.size > CLONE_VIDEO_MAX_BYTES) {
    throw new Error("That video is too large to extract audio from " +
      "(64 MB maximum). Trim it to 10–30 seconds of one clear speaker, " +
      "or export its audio as m4a/mp3.");
  }
  try {
    return await extractAudioFromVideo(file, onStage);
  } catch (caught) {
    // Only decode failures fall back to the server; a decoded but
    // silent/empty track is a real sample problem, reported as-is.
    if (caught instanceof CloneDecodeError) {
      return { file, extracted: false, serverExtraction: true };
    }
    throw caught;
  }
}

/** This browser could not decode the video's audio track at all. */
class CloneDecodeError extends Error {}

async function extractAudioFromVideo(
  file: File,
  onStage?: (stage: CloneExtractStage) => void,
): Promise<PreparedCloneSample> {
  const AudioCtor = typeof window !== "undefined"
    ? window.AudioContext
      || (window as unknown as { webkitAudioContext?: typeof AudioContext })
        .webkitAudioContext
    : undefined;
  if (!AudioCtor) {
    throw new CloneDecodeError(
      `This browser can't extract audio from ${file.name}.`);
  }
  onStage?.("reading");
  const bytes = await file.arrayBuffer();
  onStage?.("decoding");
  // Decode at the target rate so the browser resamples for us.
  let context: AudioContext;
  try {
    context = new AudioCtor({ sampleRate: CLONE_TARGET_SAMPLE_RATE });
  } catch {
    context = new AudioCtor();
  }
  let decoded: AudioBuffer;
  try {
    // decodeAudioData detaches its input: pass a copy.
    decoded = await context.decodeAudioData(bytes.slice(0));
  } catch {
    // iPhone Safari + .mov lands here: fall back to uploading the
    // original video for server-side ffmpeg extraction.
    throw new CloneDecodeError(
      `Couldn't extract audio from ${file.name} in this browser.`);
  } finally {
    void context.close().catch(() => undefined);
  }
  onStage?.("encoding");
  const channels: Float32Array[] = [];
  for (let channel = 0; channel < decoded.numberOfChannels; channel++) {
    channels.push(decoded.getChannelData(channel));
  }
  let mono = downmixToMono(channels);
  mono = resampleMono(mono, decoded.sampleRate, CLONE_TARGET_SAMPLE_RATE);
  mono = trimCloneSamples(mono, CLONE_TARGET_SAMPLE_RATE);
  const durationSeconds = mono.length / CLONE_TARGET_SAMPLE_RATE;
  if (durationSeconds < 1 || peakLevel(mono) < 0.003) {
    throw new Error(
      `No clear speech was found in ${file.name}. Use 10–30 seconds ` +
      "of one clear speaker.");
  }
  mono = normalizePeak(mono);
  const wavBytes = encodeWavPcm16(mono, CLONE_TARGET_SAMPLE_RATE);
  const base = file.name.replace(/\.[a-z0-9]+$/i, "") || "voice-sample";
  const wavFile = new File(
    [wavBytes.buffer as ArrayBuffer], `${base}.wav`, { type: "audio/wav" });
  return { file: wavFile, extracted: true, durationSeconds };
}
