import assert from 'node:assert';import fs from 'node:fs';
const page=fs.readFileSync(new URL('../web/app/dashboard/page.tsx',import.meta.url),'utf8');
const css=fs.readFileSync(new URL('../web/app/dashboard/home.module.css',import.meta.url),'utf8');
const settings=fs.readFileSync(new URL('../web/app/dashboard/settings/page.tsx',import.meta.url),'utf8');
// Precision Black mockup exact (2027-01-01): Start something + one
// glass list AI/History/Studio/Voice Studio/Smart Reply/Image Studio.
assert(page.includes('Start something'));
const order=['"AI"','"History"','"Studio"','"Voice Studio"','"Smart Reply"','"Image Studio"'];
let at=-1; for(const label of order){const i=page.indexOf(`title: ${label}`);assert(i>at,label);at=i;}
for(const href of ['/dashboard/ai','/dashboard/ai?history=1','/dashboard/studio','/dashboard/studio/voice','/dashboard/studio/reply','/dashboard/studio/image'])assert(page.includes(href),href);
assert(!page.includes('/dashboard/settings'),'Settings only in nav');
assert(page.includes('home.open')&&page.includes('>Open<'));
assert(!page.includes('↗')&&!page.includes('🤖')&&!page.includes('🎙'));
assert(css.includes('.list')&&css.includes('.indent')&&css.includes('--theme-border'));
assert(settings.includes('home.hero')&&settings.includes('<ThemePicker')&&settings.includes('<VoicePicker'));
console.log('dashboard-home-design ok');
