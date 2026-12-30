import assert from "node:assert";import fs from "node:fs";
const shell=fs.readFileSync(new URL("../web/components/DashboardShell.tsx",import.meta.url),"utf8");
const ai=fs.readFileSync(new URL("../web/app/dashboard/ai/page.tsx",import.meta.url),"utf8");
assert.ok((shell.match(/🏠/g)||[]).length>=4,"home icon in main/mobile/TABS nav");
assert.ok(ai.includes("🏠 Home"),"home icon in AI phone menu");
assert.ok(!shell.includes("⌂")&&!ai.includes("⌂"),"no thin glyph");
console.log("home-nav-icon ok");
