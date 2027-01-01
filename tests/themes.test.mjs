import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
const read=(p)=>readFileSync(new URL("../"+p,import.meta.url),"utf8");
const theme=read("web/lib/theme.ts"), picker=read("web/components/ThemePicker.tsx"),
layout=read("web/app/layout.tsx"), settings=read("web/app/dashboard/settings/page.tsx"),
globals=read("web/app/globals.css"), home=read("web/app/home-preview.module.css"),
landing=read("web/app/page.tsx");
for(const id of ["premium","black","orange","champagne","sapphire"]){
 assert.match(theme,new RegExp(`id: "${id}"`)); assert.match(globals,new RegExp(`data-theme="${id}"`));
 assert.match(layout,new RegExp(`"${id}"`));
}
assert.match(theme,/pa_theme_v2:/); assert.match(layout,/pa_theme_v2:/); assert.match(theme,/pa_email|email/);
assert.match(picker,/role="radiogroup"/); assert.match(picker,/saveTheme/);
assert.match(settings,/<ThemePicker \/>/); assert.doesNotMatch(settings,/Theme controls coming soon/);
assert.match(globals,/\.theme-grid/); assert.match(globals,/studio-generate/);
assert.match(home,/data-theme/);
assert.match(home,/aspect-ratio:9\/16/); assert.match(home,/background:#050505/);
assert.doesNotMatch(home,/hand-iphone-voice-preview/);
assert.match(landing,/precision-black-chat-phone\.webp/);
assert.match(landing,/precision-black-voice-phone\.webp/);
assert.doesNotMatch(landing,/hand-iphone|FingerTap|pv\.screen/);
assert.ok(landing.indexOf("precision-black-chat-phone")<landing.indexOf("precision-black-voice-phone"));
assert.match(theme,/name: "Precision Black"/); assert.match(theme,/DEFAULT_THEME: ThemeId = "black"/); assert.match(layout,/data-theme="black"/); assert.match(globals,/Precision Black \(approved/);
console.log("themes ok: 5 themes, picker, persistence, homepage+app CSS");
