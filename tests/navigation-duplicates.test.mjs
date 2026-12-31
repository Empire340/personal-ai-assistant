import assert from "node:assert";
import { readFileSync } from "node:fs";
const read = p => readFileSync(new URL(p, import.meta.url), "utf8");
const home = read("../web/app/dashboard/page.tsx");
const shell = read("../web/components/DashboardShell.tsx");
const shellCss = read("../web/components/DashboardShell.module.css");
const ai = read("../web/app/dashboard/ai/page.tsx");
const css = read("../web/app/globals.css");

// Home: Start something + quick links are AI and Studio only.
const start = home.slice(home.indexOf("const startLinks"), home.indexOf("];", home.indexOf("const startLinks")));
assert.equal((start.match(/href:/g) || []).length, 2, "two start links");
assert.ok(start.indexOf('"/dashboard/ai"') < start.indexOf('"/dashboard/studio"'), "AI then Studio");
for (const dup of ["Voice Studio", "Smart Reply", "Reply " + "Studio", "Image Studio", 'title: "Settings"',
  "/dashboard/studio/voice", "/dashboard/studio/reply", "/dashboard/studio/image", "/dashboard/settings"])
  assert.ok(!home.includes(dup), `home duplicate absent: ${dup}`);
assert.match(home, /subtitle="AI and Studio"/);
assert.match(home, /Chat with T-Wise/);
assert.match(home, /href="\/dashboard\/studio">🎙 Studio<\/a>/);

// DashboardShell: AI visible in TABS, History dropdown directly under it,
// collapsed by default, before MORE; Studio is the only MORE entry.
assert.match(shell, /const \[historyOpen, setHistoryOpen\] = useState\(false\)/);
assert.match(shell, /const \[studioOpen, setStudioOpen\] = useState\(false\)/);
const tabs = shell.slice(shell.indexOf(">TABS<"), shell.indexOf('className="settings-bar"'));
assert.ok(tabs.indexOf('"/dashboard"') < tabs.indexOf('"/dashboard/ai"'), "Home then AI");
assert.ok(tabs.indexOf('"/dashboard/ai"') < tabs.indexOf("history-dropdown"), "History under AI");
assert.ok(tabs.indexOf("history-dropdown") < tabs.indexOf(">MORE<"), "History before MORE");
assert.ok(tabs.indexOf(">MORE<") < tabs.indexOf("studio-dropdown"), "Studio inside MORE");
assert.equal((shell.match(/history-dropdown-button/g) || []).length, 1, "one History dropdown");
assert.match(shell, /aria-expanded=\{historyOpen\} aria-controls="shell-history-panel"/);
assert.match(shell, /aria-expanded=\{studioOpen\} aria-controls="shell-studio-panel"/);
assert.match(shell, /studioOpen\?"Close":"Open"/);
assert.ok(!shell.includes("Library / Memory"), "Library / Memory removed from MORE");
assert.ok(!shell.includes("mainNav"), "dead duplicate nav removed");
// Studio tools exist once, inside the Studio dropdown data/panel.
for (const tool of ["Voice Studio", "Smart Reply", "Image Studio"]) {
  assert.equal((shell.match(new RegExp(tool, "g")) || []).length, 1, `${tool} once in shell`);
  assert.ok(shell.indexOf(tool) < shell.indexOf(">TABS<"), `${tool} only in studioLinks`);
}
for (const route of ["/dashboard/studio/voice", "/dashboard/studio/reply", "/dashboard/studio/image"])
  assert.ok(shell.includes(route), route);
// Settings only in the settings bar (plus mobile nav + route checks);
// Memory + Admin preserved inside the Settings dropdown.
assert.match(shell, /className="settings-bar"/);
assert.match(shell, /\["memory","✦","Memory"\]/);
assert.match(shell, /Admin \/ Owner Control/);
assert.ok(!tabs.includes("Settings"), "no Settings in TABS/MORE");
assert.ok(!tabs.includes("⌄") && !tabs.includes("›") && !tabs.includes("▾"), "no little arrows");
// Search filtering preserved for tabs, Studio tools, history, settings.
assert.match(shell, /const matches = \(label: string\)/);
assert.match(shell, /visibleStudioLinks = studioLinks\.filter/);
assert.match(shell, /historyItems\.filter/);
assert.match(shellCss, /\.studio-dropdown-button\)\{/);
assert.match(shellCss, /\.studio-dropdown-list\)\{/);

// AI menu: History under Main chat (existing), MORE is Home + Studio
// dropdown only — no duplicate tools, no Library / Memory.
const more = ai.slice(ai.indexOf(">MORE<"), ai.indexOf("muse-settings-bar"));
assert.ok(!more.includes("Library / Memory"), "AI MORE Library removed");
assert.match(more, /premium-studio-dropdown/);
assert.match(more, /aria-expanded=\{studioOpen\} aria-controls="ai-studio-panel"/);
assert.match(more, /premium-studio-pill">\{studioOpen \? "Close" : "Open"\}/);
for (const tool of ["Voice Studio", "Smart Reply", "Image Studio"])
  assert.equal((more.match(new RegExp(tool, "g")) || []).length, 1, `${tool} once in AI MORE`);
assert.match(ai, /const \[studioOpen, setStudioOpen\] = useState\(false\)/);
assert.match(css, /\.premium-studio-button\{/);
assert.match(css, /\.premium-studio-panel a\{/);

console.log("navigation-duplicates: all assertions passed");

// Smart Reply rename: visible everywhere, route unchanged.
const studio = read("../web/app/dashboard/studio/page.tsx");
const smartReply = read("../web/app/dashboard/studio/reply/page.tsx");
const overlay = read("../web/components/ReplyOverlay.tsx");
for (const src of [shell, studio, ai]) assert.ok(src.includes("Smart Reply"), "Smart Reply label");
assert.ok(!shell.includes("Reply " + "Studio") && !studio.includes("Reply " + "Studio") && !ai.includes("Reply " + "Studio"), "old name absent");
assert.match(smartReply, /STUDIO · SMART REPLY/);
assert.match(smartReply, /<h1>Smart <em>Reply\.<\/em><\/h1>/);
assert.match(overlay, /<b>Smart Reply<\/b>/);
assert.ok(shell.includes('"/dashboard/studio/reply"') && studio.includes('href: "/dashboard/studio/reply"'), "route unchanged");
console.log("smart-reply rename: all assertions passed");
