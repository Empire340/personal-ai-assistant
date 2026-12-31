import assert from "node:assert";
import { readFileSync } from "node:fs";
import {
  CLONE_ACCEPT, cloneSampleKind, downmixToMono, encodeWavPcm16,
  isVideoCloneSample, normalizePeak, peakLevel, prepareCloneSample,
  resampleMono, trimCloneSamples,
} from "../web/lib/cloneSample.ts";

// Screenshot case: iPhone .mov must be video (extract), never raw upload.
assert.equal(cloneSampleKind({ name: "677df562-5a00.mov", type: "video/quicktime" }), "video");
assert.equal(isVideoCloneSample({ name: "clip.MP4", type: "" }), true);
assert.equal(cloneSampleKind({ name: "clip.m4v", type: "video/mp4" }), "video");
assert.equal(cloneSampleKind({ name: "clip.webm", type: "video/webm" }), "video");
assert.equal(cloneSampleKind({ name: "voice.m4a", type: "audio/mp4" }), "audio");
assert.equal(cloneSampleKind({ name: "voice.wav", type: "audio/wav" }), "audio");
assert.equal(cloneSampleKind({ name: "voice.mp3", type: "" }), "audio");
assert.equal(cloneSampleKind({ name: "voice.opus", type: "audio/ogg" }), "audio");
assert.equal(cloneSampleKind({ name: "notes.txt", type: "text/plain" }), "unsupported");
for (const ext of [".mov", ".mp4", ".m4v", ".webm", ".wav", ".mp3", ".m4a", ".opus"]) {
  assert.ok(CLONE_ACCEPT.includes(ext), `accept includes ${ext}`);
}

// Synthetic stereo -> mono mix.
const mono = downmixToMono([
  new Float32Array([1, 0.5, -1, 0]),
  new Float32Array([-1, 0.5, 1, 0.25]),
]);
assert.deepEqual([...mono], [0, 0.5, 0, 0.125]);

// Resample 48k -> 24k halves length, keeps endpoints sane.
const sine48 = Float32Array.from({ length: 4800 }, (_, i) => Math.sin(i / 10));
const sine24 = resampleMono(sine48, 48000, 24000);
assert.equal(sine24.length, 2400);
assert.ok(Math.abs(sine24[0]) < 1e-6);

// Trim: 60s with speech only in seconds 40-55 keeps a <=30s window
// containing the speech, edges trimmed.
const rate = 1000;
const long = new Float32Array(60 * rate);
for (let i = 40 * rate; i < 55 * rate; i++) long[i] = 0.5 * Math.sin(i / 5);
const trimmed = trimCloneSamples(long, rate, 30);
assert.ok(trimmed.length <= 30 * rate, `trimmed ${trimmed.length}`);
assert.ok(peakLevel(trimmed) > 0.4, "speech window kept");
assert.ok(trimmed.length < 20 * rate, "silence edges trimmed");

// Normalize quiet audio up, leave loud audio alone.
assert.ok(peakLevel(normalizePeak(new Float32Array([0.1, -0.05]))) > 0.8);
assert.ok(Math.abs(peakLevel(normalizePeak(new Float32Array([0.95]))) - 0.95) < 1e-6);

// WAV encoder: valid RIFF header + 16-bit PCM payload.
const wav = encodeWavPcm16(new Float32Array([0, 0.5, -0.5, 1, -1]), 24000);
assert.equal(String.fromCharCode(...wav.slice(0, 4)), "RIFF");
assert.equal(String.fromCharCode(...wav.slice(8, 12)), "WAVE");
assert.equal(String.fromCharCode(...wav.slice(36, 40)), "data");
const view = new DataView(wav.buffer, wav.byteOffset, wav.byteLength);
assert.equal(view.getUint32(24, true), 24000); // sample rate
assert.equal(view.getUint16(22, true), 1); // mono
assert.equal(view.getUint16(34, true), 16); // bits
assert.equal(view.getUint32(40, true), 10); // data bytes
assert.equal(view.getInt16(44 + 2, true), Math.round(0.5 * 0x7fff));
assert.equal(view.getInt16(44 + 6, true), 0x7fff);

// prepareCloneSample: audio passes through; unsupported + oversize
// fail clearly before any upload (no 100%-then-422).
const audioFile = new File([new Uint8Array([1, 2, 3])], "me.m4a", { type: "audio/mp4" });
const passthrough = await prepareCloneSample(audioFile);
assert.equal(passthrough.extracted, false);
assert.equal(passthrough.file, audioFile);
await assert.rejects(
  prepareCloneSample(new File(["x"], "notes.txt", { type: "text/plain" })),
  /mov, mp4/);
// Node has no AudioContext (like iPhone Safari failing to decode a
// .mov): preparation must fall back to uploading the original video
// for server-side extraction, not dead-end with an error.
const movFile = new File([new Uint8Array(8)], "clip.mov",
  { type: "video/quicktime" });
const fallback = await prepareCloneSample(movFile);
assert.equal(fallback.extracted, false);
assert.equal(fallback.serverExtraction, true);
assert.equal(fallback.file, movFile);
// Oversize video still fails clearly before any upload.
await assert.rejects(
  prepareCloneSample(new File(
    [new Uint8Array(64 * 1024 * 1024 + 1)], "big.mov",
    { type: "video/quicktime" })),
  /64 MB maximum/);

// Picker wiring: extraction + status + accept, consent/name/transcript kept.
const picker = readFileSync(new URL("../web/components/VoicePicker.tsx", import.meta.url), "utf8");
assert.ok(picker.includes("prepareCloneSample(cloneFile"));
assert.ok(picker.includes("Extracting audio…"));
assert.ok(picker.includes("prepared.serverExtraction"));
assert.ok(picker.includes("server can extract it"));
assert.ok(picker.includes("accept={CLONE_ACCEPT}"));
assert.ok(picker.includes("file: prepared.file"));
assert.ok(picker.includes("speaker's permission to clone it"));
assert.ok(picker.includes("Exact transcript of the sample"));
assert.ok(picker.includes("cloneUpload?.percent"));

console.log("clone-sample: all assertions passed");
