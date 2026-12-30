import assert from "node:assert";
import { readFileSync } from "node:fs";
const read = p => readFileSync(new URL(p, import.meta.url), "utf8");
const web = read("../web/app/dashboard/studio/voice/page.tsx");
const core = read("../api/core.py");
// Discord official: voice message = flag 8192, single audio attachment,
// NO content, duration_secs + waveform required.
assert.match(web, /JSON\.stringify\(\{ flags: 8192, attachments:/);
assert.ok(!/content: result\.text, flags/.test(web), "no content with voice flag");
assert.match(web, /duration_secs: durationSecs, waveform/);
assert.match(web, /wait=true/);
assert.match(web, /posted\.flags & 8192/);
assert.match(web, /Math\.min\(256, Math\.max\(1, Math\.round\(decoded\.duration \* 10\)\)\)/);
// Discord tap goes native webhook route, never share-sheet attach
assert.match(web, /if \(target === "Discord"\) \{ setNotice\("Paste your Discord webhook/);
// Other apps: files-only share sheet in native formats/names
assert.match(web, /navigator\.share\(\{ files: \[file\] \}\)/);
for (const n of ["voice message.opus","voice message.ogg","voice message.m4a"]) assert.ok(web.includes(`"${n}"`), n);
assert.ok(!/voice-note\.(ogg|opus|m4a|mp3)/.test(web));
assert.ok(!/attach it yourself/.test(web));
// 48kHz mono Opus conversion (Discord client spec / WhatsApp mono)
assert.ok((core.match(/"-ar", "48000"/g) || []).length >= 2);
console.log("native-voice: all assertions passed");
