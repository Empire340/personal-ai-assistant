"use client";

import { useEffect, useState } from "react";
import DropdownSection from "@/components/DropdownSection";
import VoicePicker from "@/components/VoicePicker";
import ThemePicker from "@/components/ThemePicker";
import { api, Memory, savedToken } from "@/lib/api";
import { loadSelectedVoice, saveSelectedVoice } from "@/lib/voices";
import home from "../home.module.css";
const lineIcon = (paths: React.ReactNode) => (
  <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths}</svg>
);
const profileIcon = lineIcon(<><circle cx="12" cy="8" r="4" /><path d="M4 21c1.5-4 5-6 8-6s6.5 2 8 6" /></>);
const memoryIcon = lineIcon(<><path d="M12 3v18" /><path d="M12 7c-2-2.5-6-2.5-7.5 0C3 9.5 4 13 6 14c-1 3 1.5 6 6 5" /><path d="M12 7c2-2.5 6-2.5 7.5 0C21 9.5 20 13 18 14c1 3-1.5 6-6 5" /></>);
const overlayIcon = lineIcon(<><rect x="3" y="5" width="18" height="14" rx="3" /><rect x="12" y="12" width="6" height="4" rx="1" /></>);
const voicesIcon = lineIcon(<><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0" /><path d="M12 18v3" /></>);
const appearanceIcon = lineIcon(<><circle cx="12" cy="12" r="9" /><circle cx="8.5" cy="10" r="1" fill="currentColor" /><circle cx="12" cy="7.5" r="1" fill="currentColor" /><circle cx="15.5" cy="10" r="1" fill="currentColor" /><path d="M12 21c-1 0-1.5-1-1-2 .4-.8 1.6-1 3-1" /></>);


export default function SettingsPage() {
  const [email, setEmail] = useState("Your account");
  const [memories, setMemories] = useState<Memory[]>([]);
  const [memoryState, setMemoryState] = useState("loading");
  const [overlayEnabled, setOverlayEnabled] = useState(true);
  const [voiceId, setVoiceId] = useState("aria");

  useEffect(() => {
    setEmail(localStorage.getItem("pa_email") || "Your account");
    setOverlayEnabled(localStorage.getItem("pa_overlay_enabled") !== "0");
    setVoiceId(loadSelectedVoice());

    const sync = (event: Event) => {
      if (event instanceof StorageEvent && event.key !== "pa_overlay_enabled") return;
      setOverlayEnabled(localStorage.getItem("pa_overlay_enabled") !== "0");
    };
    window.addEventListener("pa-overlay-change", sync);
    window.addEventListener("storage", sync);

    const token = savedToken();
    if (token) {
      api<{ memories: Memory[] }>("/memories", {}, token)
        .then((result) => {
          setMemories(result.memories || []);
          setMemoryState("ready");
        })
        .catch(() => setMemoryState("error"));
    } else {
      setMemoryState("error");
    }

    return () => {
      window.removeEventListener("pa-overlay-change", sync);
      window.removeEventListener("storage", sync);
    };
  }, []);

  function toggleOverlay() {
    const next = !overlayEnabled;
    localStorage.setItem("pa_overlay_enabled", next ? "1" : "0");
    setOverlayEnabled(next);
    window.dispatchEvent(new Event("pa-overlay-change"));
  }


  return (
    <div className={home.home}>
      <div className={home.hero}>
        <div className={home.eyebrow}>A SPACE THAT FITS YOU</div>
        <h1>Your <em>settings.</em></h1>
        <p>Tap a setting to open it. Themes, voices and your account — all in one premium space.</p>
        <div className={home.quick}>
          <a href="#appearance">Appearance</a>
          <a href="#voices">Voices</a>
          <a href="#profile">Profile</a>
        </div>
      </div>

      <DropdownSection id="profile" icon={profileIcon} title="Personal Profile" subtitle="Your account details" badge="CONNECTED" defaultOpen>
        <div className="profile-detail">
          <span className="detail-avatar">{email[0]?.toUpperCase()}</span>
          <div><small>EMAIL ADDRESS</small><b>{email}</b></div>
          <span className="read-only">ACCOUNT IDENTITY</span>
        </div>
      </DropdownSection>

      <DropdownSection
        id="memory"
        icon={memoryIcon}
        title="Memory"
        subtitle="Information available to your assistant"
        badge={memoryState === "ready" ? `${memories.length} ITEMS` : memoryState === "loading" ? "LOADING" : "UNAVAILABLE"}
      >
        {memoryState === "loading" ? (
          <p className="settings-note">Loading your memories…</p>
        ) : memoryState === "error" ? (
          <p className="settings-note">Couldn’t load memories right now. Try again later.</p>
        ) : memories.length ? (
          <div className="memory-list">
            {memories.map((memory) => (
              <article key={memory.id}>
                <span>✧</span>
                <div>
                  <p>{memory.text}</p>
                  <small>{memory.kind} · {memory.status}{memory.created_at ? ` · ${new Date(memory.created_at).toLocaleDateString()}` : ""}</small>
                </div>
              </article>
            ))}
          </div>
        ) : (
          <div className="memory-empty">
            <span>✧</span>
            <div><b>Nothing saved here yet.</b><p>As useful context becomes available, you’ll be able to see it here.</p></div>
          </div>
        )}
      </DropdownSection>

      <DropdownSection
        id="overlay"
        icon={overlayIcon}
        title="Overlay / Picture-in-Picture"
        subtitle="Quick replies across your dashboard"
        badge={overlayEnabled ? "ON" : "OFF"}
      >
        <div className="overlay-setting-control">
          <div>
            <b>Reply overlay</b>
            <small>{overlayEnabled ? "Floating reply button is available on dashboard pages." : "Floating reply button is currently hidden."}</small>
          </div>
          <button
            type="button"
            className={`overlay-switch ${overlayEnabled ? "on" : ""}`}
            role="switch"
            aria-checked={overlayEnabled}
            aria-label="Reply overlay"
            onClick={toggleOverlay}
          >
            <span />
          </button>
        </div>
        <p className="settings-note">
          The in-app overlay floats on all dashboard pages. Document Picture-in-Picture can pop it into a separate
          browser window where supported. A true overlay on top of other phone apps requires the native mobile app;
          the web app cannot draw over other apps.
        </p>
      </DropdownSection>

      <DropdownSection
        id="voices"
        icon={voicesIcon}
        title="Voices"
        subtitle="Pick, search, clone — used in AI chat and Voice Studio"
        badge="FISH AUDIO"
      >
        <VoicePicker
          value={voiceId}
          onChange={(id) => {
            setVoiceId(id);
            saveSelectedVoice(id);
            window.dispatchEvent(new Event("pa-voice-change"));
          }}
        />
        <p className="settings-note">
          Elon Musk is your added voice. Search for any Fish Audio voice or clone one,
          and it joins the Select voice list by name.
        </p>
      </DropdownSection>

      <DropdownSection id="appearance" icon={appearanceIcon} title="Appearance" subtitle="Five premium looks — pick your best" badge="5 THEMES">
        <ThemePicker />
      </DropdownSection>

    </div>
  );
}
