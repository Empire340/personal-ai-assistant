import assert from "node:assert";
import { readFileSync } from "node:fs";
const read = p => readFileSync(new URL(p, import.meta.url), "utf8");
const page = read("../web/app/dashboard/ai/page.tsx");
const voices = read("../web/lib/voices.ts");

// Unlock on every gesture that can lead to speech: Live, Dictate
// (start AND stop-&-send), Send/Enter/suggestion/retry.
assert.match(voices, /unlockAudio: \(\) => void;/);
assert.match(page, /if \(userGesture\) live\.unlockAudio\(\);/);
assert.match(page, /send\(undefined, input, spokenRepliesRef\.current, true\)/);
assert.match(page, /function startLiveFromComposer\(\) \{\s*\/\/[^\n]*\n\s*live\.unlockAudio\(\);/);
assert.match(page, /function toggleDictation\(\) \{\s*live\.unlockAudio\(\);/);
assert.match(voices, /function stopDictation\(\) \{\s*unlockAudio\(\);/);
assert.match(voices, /function startLive\(\) \{[^}]*unlockAudio\(\);/s);
assert.match(voices, /function startDictation\(\) \{[^}]*unlockAudio\(\);/s);

// Unlock covers all three paths synchronously, never interrupts
// speech already playing, primer pause cannot kill a real reply.
assert.match(voices, /context\.createBuffer\(1, 1, context\.sampleRate\)/);
assert.match(voices, /player\.src === primer/);
assert.match(voices, /synth\.getVoices\(\);/);
assert.match(voices, /synthPrimedRef/);
assert.match(voices, /!playingRef\.current && !speakingRef\.current/);

// Suspended-context silent-playback trap avoided: element only
// routed through analyser while context is running; routed-but-
// suspended falls back to a fresh unrouted element.
assert.match(voices, /context\.state !== "running"\) return null;/);
assert.match(voices, /routedSuspended/);
assert.match(voices, /new Audio\(\) : shared/);

// Fish bytes preserved for WebAudio buffer playback + decode copy.
assert.match(page, /function makeAudioBlob\(/);
assert.match(page, /live\.playReply\(outcome\.url, text,\s*outcome\.blob, \{ browserFallback: false \}\)/);
assert.match(voices, /decodeAudioData\(\s*\(await blob\.arrayBuffer\(\)\)\.slice\(0\)\)/);
assert.match(voices, /createBufferSource\(\)/);
assert.match(voices, /fish-webaudio/);

// speechSynthesis: voiceschanged wait, voice pick, watchdogs,
// one retry, detailed safe reasons, Chrome resume workaround.
assert.match(voices, /voiceschanged/);
assert.match(voices, /waitForVoices\(synth/);
assert.match(voices, /no voices \(voiceschanged never delivered any\)/);
assert.match(voices, /speechErrorReason\(event\.error/);
assert.match(voices, /never started \(blocked or no audio output\)/);
assert.match(voices, /started but never finished/);
assert.match(voices, /speakBrowserOnce\(text, gen, 1\)/);
assert.match(voices, /synth\.resume\(\)/);

// Availability probe: API presence alone is not enough — an empty
// voice list (cloud browser) means no browser fallback, so the page
// must not abort Fish at 3s.
assert.match(voices, /browserSpeechAvailable: \(\) => Promise<boolean>;/);
assert.match(voices, /async function browserSpeechAvailable\(\): Promise<boolean>/);
assert.match(voices, /return \(await waitForVoices\(synth, 1200\)\)\.length > 0;/);
assert.match(page, /fishWaitMs\(firstSentence, available\)/);

// Detailed status: Fish reason + browser reason reach the user,
// generic "couldn't play" alone is gone.
assert.match(page, /live voice: \$\{outcome\.error\}; browser speech: \$\{spoken\.reason\}/);
assert.match(page, /Voice reply was partial/);
assert.match(page, /Live voice took longer than/);
assert.match(page, /safeVoiceReason/);
assert.ok(!voices.includes("Couldn't play audio — ${result.reason}"),
  "queue must not overwrite reply-level partial status");
assert.match(voices, /browserFallback !== false/);
assert.match(page, /browserFallback: false/);
assert.match(voices, /NotAllowedError/);
assert.ok(!page.includes("neither the selected voice nor browser speech could play here"),
  "generic confirmation failure note removed");

// Same-slot fallback preserves sentence order; interruption is
// not reported as a failure.
assert.match(voices, /pumpPlayQueue/);
assert.match(voices, /Fish audio: \$\{result\.reason\}; browser speech:/);
assert.match(voices, /reason !== "interrupted"/);
console.log("audio-playback: all assertions passed");
