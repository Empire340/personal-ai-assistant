import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
const voice = readFileSync(new URL("../web/app/dashboard/studio/voice/page.tsx", import.meta.url), "utf8");
const image = readFileSync(new URL("../web/app/dashboard/studio/image/page.tsx", import.meta.url), "utf8");
// iOS/Safari progressive preview (ManagedMediaSource + first-chunk blob)
assert.match(voice, /ManagedMediaSource/);
assert.match(voice, /Preview playing — the rest is still generating/);
assert.match(voice, /voice-preview-audio/);
assert.match(voice, /Generating voice… \$\{seconds\}s/);
assert.match(voice, /disableRemotePlayback = true/);
// Image elapsed progress + explicit deadline
assert.match(image, /Creating your image… \$\{elapsed\}s/);
assert.match(image, /timeoutMs: 120_000/);
console.log("generation-speed ok");
