import assert from "node:assert/strict";
import fs from "node:fs";
const read = (p) => fs.readFileSync(new URL(p, import.meta.url), "utf8");

// Manifest share target: GET /dashboard with title/text/url params.
const manifest = read("../web/app/manifest.ts");
assert.match(manifest, /share_target:\s*\{\s*action: "\/dashboard", method: "GET", params: \{ title: "title", text: "text", url: "url" \} \}/);

// Pure routing logic, executed for real.
const lib = await import("../web/lib/shareRouting.ts");
const q = (s) => new URLSearchParams(s);
assert.equal(lib.parseSharedText(q("text=Hello+there")), "Hello there");
assert.equal(lib.parseSharedText(q("title=News&text=Read+this&url=https://x.co/a")),
  "News\nRead this\nhttps://x.co/a");
// Url already inside the text is not duplicated; title equal to text neither.
assert.equal(lib.parseSharedText(q("text=see+https://x.co/a&url=https://x.co/a")), "see https://x.co/a");
assert.equal(lib.parseSharedText(q("title=Same&text=Same")), "Same");
assert.equal(lib.parseSharedText(q("")), "");
assert.equal(lib.hasSharedParams(q("text=%20")), false);
assert.equal(lib.hasSharedParams(q("url=https://x.co")), true);
assert.deepEqual(lib.shareDestination("quick"), { storageKey: "pa-shared-quick-response", href: "/dashboard" });
assert.deepEqual(lib.shareDestination("chat"), { storageKey: "pa-shared-chat", href: "/dashboard/ai" });

// Picker asks, preserves, routes both ways.
const router = read("../web/components/ShareRouter.tsx");
assert.match(router, /Where should this go\?/);
assert.match(router, /Quick response/);
assert.match(router, /Chat with T-Wise/);
assert.match(router, /stashSharedText\("quick", shared\)/);
assert.match(router, /stashSharedText\("chat", shared\)/);
assert.match(router, /assign\("\/dashboard\/ai"\)/);
assert.match(router, /\{shared\}/); // exact text previewed, not altered

// Quick response no longer auto-grabs share params; only the pick opens it.
const overlay = read("../web/components/ReplyOverlay.tsx");
assert.ok(!overlay.includes('params.get("text")'), "overlay must not consume share params directly");
assert.match(overlay, /takeSharedText\("quick"\)/);
assert.match(overlay, /QUICK_RESPONSE_EVENT/);

// Chat prefills composer, never auto-sends shared text.
const ai = read("../web/app/dashboard/ai/page.tsx");
assert.match(ai, /takeSharedText\("chat"\)/);
assert.match(ai, /setInput\(shared\)/);
assert.ok(!/takeSharedText\("chat"\)[^}]*send\(/.test(ai));

// Picker mounted in the dashboard shell (share landing route).
const shell = read("../web/components/DashboardShell.tsx");
assert.match(shell, /<ShareRouter \/>/);

console.log("share-routing ok");
