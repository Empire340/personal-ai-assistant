import assert from "node:assert";
import fs from "node:fs";
const read = (p) => fs.readFileSync(new URL("../" + p, import.meta.url), "utf8");
const settings = read("web/app/dashboard/settings/page.tsx");
const admin = read("web/app/dashboard/admin/page.tsx");
const preview = read("web/app/preview/page.tsx");
for (const src of [settings, admin, preview]) {
  assert(!/[🎨🎙👤🧠🪟🤖🛡]/.test(src), "no emoji icons in settings/admin/preview");
}
assert(settings.includes("lineIcon"), "settings uses line icons");
const globals = read("web/app/globals.css");
assert(globals.includes('html[data-theme="black"] .admin-state'), "admin state dark in Precision Black");
assert(globals.includes("--theme-selected-bg:#fff"), "selected pill white in Precision Black");
const previewCss = read("web/app/preview/preview.module.css");
assert(previewCss.includes('html[data-theme="black"]) .page'), "preview follows Precision Black");
console.log("design-advance ok");
