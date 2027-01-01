import assert from "node:assert";
import { readFileSync } from "node:fs";
const read = p => readFileSync(new URL(p, import.meta.url), "utf8");
const web = read("../web/app/dashboard/studio/voice/page.tsx");
const core = read("../api/core.py");
const main = read("../api/main.py");
// Discord official: voice message = flag 8192, single audio attachment,
// NO content, duration_secs + waveform required.
// Direct bot send: channel ID in the page, token only on the server.
assert.match(web, /discordDefaultChannelId = "1473474881285787917"/);
assert.match(web, /localStorage\.getItem\(discordChannelStorageKey\)/);
assert.match(web, /localStorage\.setItem\(discordChannelStorageKey, channelId\)/);
assert.match(web, /form\.append\("channel_id", channelId\)/);
assert.match(web, /form\.append\("duration_secs", String\(durationSecs\)\)/);
assert.match(web, /form\.append\("waveform", waveform\)/);
assert.match(web, /apiUpload<[^>]+>\("\/voice\/discord", form, token/);
assert.match(web, /posted\.flags & 8192/);
assert.ok(!/webhook/i.test(web), "no webhook route left in Voice Studio");
assert.ok(!/DISCORD_BOT_TOKEN/.test(web.replace(/\(DISCORD_BOT_TOKEN\), never/, "")), "bot token never in page code");
assert.match(core, /"flags": 8192, "attachments":/);
assert.match(core, /"duration_secs": duration/);
assert.match(core, /"waveform": _base64\.b64encode\(bars\)\.decode\(\)/);
assert.match(core, /DISCORD_BOT_TOKEN/);
assert.match(core, /f"Bot \{token\}"/);
assert.match(main, /@app\.post\("\/voice\/discord"\)/);
assert.match(main, /user: dict = Depends\(current_user\)/);
assert.match(web, /Math\.min\(256, Math\.max\(1, Math\.round\(decoded\.duration \* 10\)\)\)/);
// Discord tap goes native direct route, never share-sheet attach
assert.match(web, /if \(target === "Discord"\) \{ setNotice\("Check the Discord channel ID below/);
// Other apps: files-only share sheet in native formats/names
assert.match(web, /navigator\.share\(\{ files: \[file\] \}\)/);
for (const n of ["voice message.opus","voice message.ogg","voice message.m4a"]) assert.ok(web.includes(`"${n}"`), n);
assert.ok(!/voice-note\.(ogg|opus|m4a|mp3)/.test(web));
assert.ok(!/attach it yourself/.test(web));
// 48kHz mono Opus conversion (Discord client spec / WhatsApp mono)
assert.ok((core.match(/"-ar", "48000"/g) || []).length >= 2);
console.log("native-voice: all assertions passed");
