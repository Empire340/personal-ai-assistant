import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { voiceGenerationDeadlineMs } from "../web/lib/voiceLogic.ts";

const page = readFileSync(
  new URL("../web/app/dashboard/studio/voice/page.tsx", import.meta.url),
  "utf8",
);

// Short notes keep the proven 120s deadline.
assert.equal(voiceGenerationDeadlineMs(50, 0), 120_000);
assert.equal(voiceGenerationDeadlineMs(300, -2), 120_000);

// Jan 2 live case: 1,008-char message, Tags expanded to 1,644
// chars, Calm & slow. The fixed 120s deadline killed it mid-stream
// with the preview already playing; it must now get minutes.
assert.equal(voiceGenerationDeadlineMs(1644, -2), 360_000);
assert.ok(voiceGenerationDeadlineMs(1644, -2) > 300_000);
// Same tagged length at natural pace still scales well past 120s.
assert.equal(voiceGenerationDeadlineMs(1644, 0), 300_000);
// Pre-tag length alone (1,008 calm) also scales.
assert.equal(voiceGenerationDeadlineMs(1008, -2), 240_000);
// Monotonic in length, capped at 10 minutes.
assert.ok(
  voiceGenerationDeadlineMs(2000, -2) >
    voiceGenerationDeadlineMs(1000, -2),
);
assert.equal(voiceGenerationDeadlineMs(20000, -2), 600_000);
assert.equal(voiceGenerationDeadlineMs(0, 0), 120_000);

// Both the stream timer and the JSON fallback use the scaled
// deadline — no fixed 120s generation cutoff remains in the page.
assert.match(page, /voiceGenerationDeadlineMs\(snapshot\.text\.length, snapshot\.pace\)/);
assert.doesNotMatch(page, /timeoutMs: 120_000/);
assert.doesNotMatch(page, /stream-timeout"\)\), 120_000/);
// Honest long-note wait notice instead of promising ~90 seconds.
assert.match(page, /this long message can take up to about/);
// Completeness marker guarantee unchanged.
assert.match(page, /MUSK-AI-VOICE-COMPLETE/);
assert.match(page, /did not finish generating, so nothing was saved/);

// Player: streaming duration is Infinity until the stream ends;
// it must show --:--, never Infinity:NaN, then the real duration.
assert.match(page, /Number\.isFinite\(duration\)/);
assert.match(page, /"--:--"/);
assert.match(page, /onDurationChange/);
assert.doesNotMatch(page, /duration \? clock\(duration\)/);

console.log("voice-longnote ok");
