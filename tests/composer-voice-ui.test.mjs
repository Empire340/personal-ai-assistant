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

// Modern premium switch + clear Live/Dictate/Interrupt, accessible.
assert.match(page, /premium-voice-dock/);
assert.match(page, /role="switch" aria-checked=\{voiceOn\} aria-label="Spoken voice replies"/);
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
assert.match(voices, /monitorPlayback\(player\)/);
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

console.log("composer-voice-ui: all assertions passed");
