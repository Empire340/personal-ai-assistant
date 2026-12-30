import assert from "node:assert";
import { readFileSync } from "node:fs";

// Every generated voice note file is named exactly "voice message"
// plus its format extension, in every app, download and webhook.
const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const web = read("../web/app/dashboard/studio/voice/page.tsx");
for (const name of ["voice message.opus", "voice message.ogg", "voice message.m4a", "voice message.mp3"]) {
  assert.ok(web.includes(`"${name}"`), `web missing ${name}`);
}
// WhatsApp .opus, Telegram/Discord .ogg, Signal .m4a all come from the one map,
// and the Discord webhook attachment + upload reuse the Discord spec filename.
assert.match(web, /WhatsApp: \{[^}]*filename: voiceMessageFilename\.opus/);
assert.match(web, /Telegram: \{[^}]*filename: voiceMessageFilename\.ogg/);
assert.match(web, /Signal: \{[^}]*filename: voiceMessageFilename\.m4a/);
assert.match(web, /Discord: \{[^}]*filename: voiceMessageFilename\.ogg/);
assert.match(web, /attachments: \[\{ id: 0, filename: shareSpecs\.Discord\.filename/);
assert.match(web, /form\.append\("files\[0\]", blob, shareSpecs\.Discord\.filename\)/);

for (const path of ["../app.py", "../streamlit_app.py", "../v8/app.py"]) {
  const source = read(path);
  for (const name of ["voice message.opus", "voice message.ogg", "voice message.m4a", "voice message.mp3"]) {
    assert.ok(source.includes(`"${name}"`), `${path} missing ${name}`);
  }
  assert.ok(!/(voice-note|empire-voice(-note)?)\.(ogg|opus|m4a|mp3)/.test(source), `${path} still has an old filename`);
}
assert.ok(!/(voice-note|empire-voice(-note)?)\.(ogg|opus|m4a|mp3)/.test(web), "web still has an old filename");
console.log("voice-message-filename: all assertions passed");
