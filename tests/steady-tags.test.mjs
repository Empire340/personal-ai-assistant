import assert from "node:assert/strict";
import fs from "node:fs";
const page = fs.readFileSync(new URL("../web/app/dashboard/studio/voice/page.tsx", import.meta.url), "utf8");
// Pause/break signs are tappable tags now.
for (const t of ['"pause"', '"short pause"', '"long pause"', '"long break"'])
  assert.ok(page.includes(t), t);
// Local fallback mirrors the backend steady anchoring.
assert.match(page, /anchorSteadyTags/);
assert.match(page, /same voice and tuning throughout/);
assert.match(page, /\[same steady natural voice\]/);
assert.match(page, /in the same steady natural voice/);
for (const cue of ['"long break": "long pause"', '"quick pause": "short pause"',
                   'sighing: "soft sigh"', 'chuckling: "soft chuckle"',
                   'laughing: "soft laugh"'])
  assert.ok(page.includes(cue), cue);
// User tags are preserved, not stripped, by the local fallback.
assert.ok(!/const plain = value\.replace.*\n.*return `\$\{tag\} \$\{plain\}`/.test(page));
assert.match(page, /every tag keeps the same steady, natural voice/);
console.log("steady-tags ok");
assert.match(page, /function enhancePunctuation/);
assert.match(page, /function distributeTags/);
assert.match(page, /never clustered/);
// A little natural stuttering in the local fallback, mirroring backend.
assert.match(page, /function addHesitations/);
assert.match(page, /addHesitations\(distributeTags/);
assert.match(page, /never inside\s*\n?\s*\*?\s*names, numbers, quotations or code/);
assert.match(page, /\[calm and sincere\]/);
