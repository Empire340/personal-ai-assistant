"use client";
import { useEffect, useState } from "react";
import { THEMES, loadTheme, saveTheme, type ThemeId } from "@/lib/theme";


/* Premium blended theme list: bold Selected / Tap-to-use pills,
   theme-aware cards, soft glow instead of an accent ring. No arrows.
   Scoped here so globals/homepage stay untouched. */
const premiumStyles = `
.theme-picker .theme-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:11px;margin:0 0 12px}
.theme-picker .theme-card{display:grid;gap:8px;padding:15px;border:1px solid var(--theme-border,#f0ddd6)!important;border-radius:20px;background:linear-gradient(145deg,var(--theme-surface,#fffdfb),var(--theme-soft,#fff1ea))!important;color:var(--theme-text,#2a1a16)!important;text-align:left;cursor:pointer;box-shadow:0 9px 24px var(--theme-shadow,rgba(90,30,20,.11));-webkit-tap-highlight-color:transparent;transition:transform .16s ease,box-shadow .16s ease}
.theme-picker .theme-card:hover{transform:translateY(-1px);box-shadow:0 13px 30px var(--theme-shadow,rgba(90,30,20,.15)),0 0 14px var(--theme-soft,#fff1ea)}
.theme-picker .theme-card:focus-visible{outline:none;box-shadow:0 0 0 4px var(--theme-soft,#fff1ea),0 12px 28px var(--theme-shadow,rgba(90,30,20,.15))}
.theme-picker .theme-card.selected{border-color:var(--theme-border,#f0ddd6)!important;background:linear-gradient(145deg,var(--theme-soft,#fff1ea),var(--theme-bg3,#f6eefc))!important;box-shadow:0 13px 32px var(--theme-shadow,rgba(90,30,20,.16)),0 0 16px var(--theme-soft,#fff1ea)}
.theme-picker .theme-swatch{display:block;height:54px;border-radius:15px;border:1px solid var(--theme-border,#f0ddd6);box-shadow:inset 0 1px 0 rgba(255,255,255,.35)}
.theme-picker .theme-card b{font-size:17px;font-weight:800;line-height:1.25}
.theme-picker .theme-card small{color:var(--theme-muted,#6f5a54);font-size:13px;font-weight:600;line-height:1.45}
.theme-picker .theme-state{justify-self:start;border-radius:999px;padding:8px 14px;border:1px solid var(--theme-border,#f0ddd6);background:var(--theme-surface,#fffdfb);color:var(--theme-accent,#e10600);font:800 12px Arial,Helvetica,sans-serif;letter-spacing:.05em;box-shadow:0 6px 16px var(--theme-shadow,rgba(90,30,20,.10))}
.theme-picker .theme-card.selected .theme-state{border-color:transparent;background:linear-gradient(135deg,var(--theme-accent,#e10600),var(--theme-accent2,#ff7a66));color:var(--theme-on-accent,#fff);box-shadow:0 7px 18px var(--theme-shadow,rgba(90,30,20,.16))}
.theme-picker .settings-note{margin:0;padding:13px 15px;border:1px solid var(--theme-border,#f0ddd6);border-radius:16px;background:linear-gradient(135deg,var(--theme-surface,#fffdfb),var(--theme-soft,#fff1ea));color:var(--theme-muted,#6f5a54);font-size:13.5px;font-weight:600;line-height:1.55}
@media(max-width:430px){.theme-picker .theme-grid{grid-template-columns:1fr 1fr;gap:9px}.theme-picker .theme-card{padding:12px;border-radius:18px}.theme-picker .theme-card b{font-size:15.5px}}
@media(prefers-reduced-motion:reduce){.theme-picker .theme-card{transition:none}.theme-picker .theme-card:hover{transform:none}}
`;

export default function ThemePicker() {
  const [selected, setSelected] = useState<ThemeId>("premium");
  useEffect(() => {
    setSelected(loadTheme(localStorage.getItem("pa_email")));
  }, []);
  function pick(id: ThemeId) {
    setSelected(id);
    saveTheme(id, localStorage.getItem("pa_email"));
  }
  return (
    <div className="theme-picker">
      <style>{premiumStyles}</style>
      <div className="theme-grid" role="radiogroup" aria-label="App theme">
        {THEMES.map((theme) => (
          <button key={theme.id} type="button" role="radio" aria-checked={selected === theme.id}
            className={`theme-card${selected === theme.id ? " selected" : ""}`} onClick={() => pick(theme.id)}>
            <span className="theme-swatch" style={{ background: theme.swatch }} aria-hidden="true" />
            <b>{theme.name}</b><small>{theme.note}</small>
            <span className="theme-state">{selected === theme.id ? "✓ Selected" : "Tap to use"}</span>
          </button>
        ))}
      </div>
      <p className="settings-note">Your theme is saved for your account on this device and applies across Musk AI.</p>
    </div>
  );
}
