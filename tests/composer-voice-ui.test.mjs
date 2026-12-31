import assert from "node:assert";
import { readFileSync } from "node:fs";
const read = p => readFileSync(new URL(p, import.meta.url), "utf8");
const page = read("../web/app/dashboard/ai/page.tsx");
const voices = read("../web/lib/voices.ts");
const css = read("../web/app/globals.css");

// Send is a little paper plane SVG, never an arrow/emoji glyph.
assert.match(page, /function PaperPlaneIcon\(\)/);
assert.match(page, /aria-label="Send message"><PaperPlaneIcon\/>/);
assert.ok(!/aria-label="Send message">↑/.test(page), "no arrow send glyph");

// Old-fashioned voice bar/strip/emoji mic are gone from the composer.
assert.ok(!page.includes("chat-voice-toggle"), "old top voice toggle removed");
assert.ok(!page.includes("plain-voice-strip"), "old voice strip removed");
assert.ok(!page.includes("chat-mic-button"), "old composer mic removed");

// Live/Dictate integrated in composer row; NO Voice on/off switch,
// NO separate dock, NO selected-voice status, NO replay button.
assert.ok(!page.includes("premium-voice-dock"), "separate voice dock removed");
assert.ok(!page.includes("premium-voice-switch"), "voice switch removed");
assert.ok(!page.includes("voiceOn"), "voice on/off state removed");
assert.ok(!page.includes("Replay"), "no replay button on live replies");
assert.ok(!page.includes("is selected"), "no selected-voice status");
assert.ok(!voices.includes("Tap Replay"), "autoplay note has no replay instruction");
assert.match(page, /composer-with-voice/);
assert.match(page, /composer-main/);
assert.match(page, /composer-voice-actions/);
assert.ok(page.indexOf("composer-main") < page.indexOf('aria-label="Start live voice"'), "Live inside composer");
assert.ok(page.indexOf('aria-label="Start live voice"') < page.indexOf('aria-label="Send message"'), "Live/Dictate beside send");
assert.match(css, /\.plain-composer\.composer-with-voice\{display:grid!important/);
assert.match(css, /\.composer-main\{display:flex/);
// Clicking Live turns spoken replies on itself; dictation is text-only.
assert.match(page, /spokenRepliesRef\.current/);
assert.match(page, /detectVoiceAction\(message\)/);
assert.match(page, /isPureVoiceCommand\(message\)/);
// Audible guarantee: Fish deadline depends on whether browser
// speech really has voices (3s/8s with fallback, 20s/12s without),
// late Fish abandoned (no duplicate speech), generating status and
// Interrupt shown while waiting, cancel aborts Fish immediately.
assert.match(page, /fishWaitMs\(firstSentence, available\)/);
assert.match(page, /live\.browserSpeechAvailable\(\)/);
assert.match(page, /awaitFishOutcome\(request, firstSentence\)/);
assert.match(page, /generateLiveAudio\(text, token, true\)/);
assert.ok(!page.includes("FISH_FIRST_SENTENCE_WAIT_MS"),
  "no unconditional 3s Fish abort in page");
assert.match(page, /live\.speakBrowser\(text\)/);
assert.match(page, /speechState\.serverSucceeded/);
assert.match(page, /browserFallback: false/);
assert.match(page, /Voice reply was partial/);
assert.match(voices, /speechSynthesis/);
assert.match(voices, /function speakBrowser/);
assert.match(voices, /async function browserSpeechAvailable/);
assert.match(voices, /waitForVoices\(synth, 1200\)/);
assert.match(voices, /window\.speechSynthesis\?\.cancel\(\)/);
assert.match(page, /onInterrupt: \(\) => \{ cancelVoiceGeneration\(\); \}/);
assert.match(page, /voiceGenerating \? "Generating voice…"/);
assert.match(page, /\(speaking \|\| voiceGenerating\) && <button[^>]*aria-label="Interrupt the voice reply"/);
assert.match(page, /fishControllersRef\.current\.forEach\(controller => controller\.abort\(\)\)/);
assert.match(page, /cancelVoiceGeneration\(\); live\.stopSpeaking\(\);/);
assert.match(page, /cancelVoiceGeneration\(\);\s*live\.stopLive\(\);/);
assert.match(page, /live\.playReply\(outcome\.url, text,\s*outcome\.blob, \{ browserFallback: false \}\)/);
assert.match(voices, /onSend: \(text: string, mode: "live" \| "dictation"\) => void;/);
assert.match(page, /aria-label="Start live voice"/);
assert.match(page, /aria-label="End live voice"/);
assert.match(page, /aria-pressed=\{live\.dictating\}/);
assert.match(page, /aria-label="Interrupt the voice reply"/);
assert.match(page, /Stop & send/);

// Red orb logo with waves driven by the real audio level.
assert.match(page, /src="\/musk-ai-orb\.webp"/);
assert.match(page, /premium-voice-wave wave-one/);
assert.match(page, /"--voice-level": Math\.max\(0, Math\.min\(1, level\)\)/);
assert.match(page, /<VoiceOrb level=\{live\.audioLevel\}/);
assert.match(css, /\.premium-voice-orb-core\{[^}]*scale\(calc\(1 \+ var\(--voice-level\)/);
assert.match(css, /@keyframes premium-voice-wave/);
assert.match(css, /@keyframes premium-orb-fallback/);
assert.match(css, /prefers-reduced-motion:reduce/);

// Hook exposes smoothed/throttled level from mic RMS and playback analyser.
assert.match(voices, /audioLevel: number;/);
assert.match(voices, /function publishAudioLevel\(raw: number/);
assert.match(voices, /createMediaElementSource\(player\)/);
assert.match(voices, /monitorPlayback\(\(\) =>/);
assert.match(voices, /rms - noiseFloorRef\.current/);
assert.match(voices, /playbackContextRef\.current\?\.close\(\)/);

// History: dropdown only, directly under Main chat, collapsed default.
assert.match(page, /const \[historyOpen, setHistoryOpen\] = useState\(false\)/);
assert.ok(page.indexOf("Main chat") < page.indexOf("premium-history-dropdown"), "history under main chat");
assert.ok(page.indexOf("premium-history-dropdown") < page.indexOf(">MORE<"), "history before MORE");
assert.match(page, /aria-expanded=\{historyOpen\} aria-controls="ai-history-panel"/);
assert.match(page, /premium-history-pill">\{historyOpen \? "Close" : "Open"\}/);
assert.match(page, /placeholder="Search history"/);
assert.ok(!page.includes("SIDE CHATS"), "always-visible history section removed");
assert.equal((page.match(/premium-history-button/g) || []).length, 1, "one history dropdown button");
assert.match(css, /\.premium-history-button[,\{]/);

// Text streams/completes without waiting Fish: no blocking
// /voice-chat call, sentence TTS queued async in live mode only.
assert.ok(!page.includes('api<VoiceResponse>("/voice-chat"'),
  "blocking voice-chat await removed");
assert.match(page, /extractSentences\(speechTail \+ fresh, final\)/);
assert.match(page, /let generationSlots = 3;/);
assert.match(page, /acquireGenerationSlot/);
assert.match(page, /playbackChain = playbackChain\.then/);
assert.ok(!page.includes("ttsChain"), "serial TTS chain removed");
assert.match(page, /Done the moment text is done/);
assert.match(voices, /playQueueRef/);
assert.match(voices, /pumpPlayQueue/);
const admin = read("../web/app/dashboard/admin/page.tsx");
assert.match(admin, /Chat speed diagnostics/);
assert.match(admin, /chat_timings/);
assert.match(admin, /provider_attempts/);
assert.match(admin, /Live voice \(TTS\) attempts/);
assert.match(admin, /tts_attempts/);
console.log("composer-voice-ui: all assertions passed");

// Short confirmations only.
assert.match(page, /"Voice on\."/);
assert.match(page, /"Voice off\."/);
assert.match(page, /"Live ended\."/);
assert.ok(!page.includes("I'll speak my replies from now on"));
