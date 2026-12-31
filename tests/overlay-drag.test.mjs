import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
const s = readFileSync(new URL("../web/components/ReplyOverlay.tsx", import.meta.url), "utf8");
assert.match(s, /lastPos/);
assert.match(s, /drag\.lastPos \?\? clampPos/);
assert.match(s, /removeItem\("pa_overlay_orb_pos_v2"\)/);
assert.match(s, /touchAction:"none"/);
console.log("overlay-drag: all assertions passed");
