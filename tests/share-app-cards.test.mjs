import assert from "node:assert/strict";
import fs from "node:fs";
const page = fs.readFileSync(new URL("../web/app/dashboard/studio/voice/page.tsx", import.meta.url), "utf8");
const css = fs.readFileSync(new URL("../web/app/globals.css", import.meta.url), "utf8");
// Order preserved
const order = ["WhatsApp", "Telegram", "Signal", "Discord"].map(n => page.indexOf(`"${n}"`, page.indexOf("share-app-grid")));
assert.ok(order.every((v,i)=> v>0 && (i===0 || v>order[i-1])), "app order");
// Logo + bold name + voice message naming preserved
assert.match(page, /ShareAppIcon/);
assert.match(page, /share-app-logo/);
assert.match(page, /share-app-name/);
for (const f of ["voice message.opus","voice message.ogg","voice message.m4a"]) assert.ok(page.includes(f), f);
assert.ok(!/voice-note\.(ogg|opus|m4a|mp3)/.test(page), "no old filename");
// Platform colours, blended, no ring
for (const c of ["share-app-whatsapp","share-app-telegram","share-app-signal","share-app-discord"]) assert.ok(css.includes(c), c);
for (const hex of ["#128c4b","#1d8fd1","#2c5fe3","#4752c4"]) assert.ok(css.toLowerCase().includes(hex), hex);
const block = css.slice(css.indexOf("Send app cards bear platform"));
assert.ok(!/box-shadow:0 0 0 [2-9]px/.test(block), "no ring");
assert.match(block, /font-weight:800/);
console.log("share-app-cards ok");
