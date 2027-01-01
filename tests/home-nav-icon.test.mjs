import assert from "node:assert";import fs from "node:fs";
const shell=fs.readFileSync(new URL("../web/components/DashboardShell.tsx",import.meta.url),"utf8");
const ai=fs.readFileSync(new URL("../web/app/dashboard/ai/page.tsx",import.meta.url),"utf8");
// Precision Black mockup: clean line icons, no emoji icons in nav.
assert.ok(shell.includes('NavIcon name="home"'),"home line icon in TABS nav");
assert.ok(shell.includes('"/dashboard", "home", "Home"'),"home line icon in mobile nav");
assert.ok(shell.includes('NavIcon name="sparkle"')&&shell.includes('NavIcon name="gear"'),"AI/Settings line icons");
assert.ok(!shell.includes("🏠")&&!shell.includes("🤖")&&!ai.includes("🤖"),"no emoji nav icons");
assert.ok(ai.includes("Chat with T-Wise")&&ai.includes("musk-ai-orb.webp"),"orb + title in chat header");
console.log("home-nav-icon ok");
