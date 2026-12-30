"use client";
import { useEffect, useState } from "react";
import { THEMES, loadTheme, saveTheme, type ThemeId } from "@/lib/theme";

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
    <div>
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
