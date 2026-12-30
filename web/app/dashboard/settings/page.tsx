"use client";

import { useEffect, useState } from "react";
import DropdownSection from "@/components/DropdownSection";
import VoicePicker from "@/components/VoicePicker";
import ThemePicker from "@/components/ThemePicker";
import { api, Memory, savedToken } from "@/lib/api";
import { loadSelectedVoice, saveSelectedVoice } from "@/lib/voices";
import home from "../home.module.css";

const simpleSettings = [
  {
    id: "personality",
    icon: "✨",
    title: "Assistant Personality",
    subtitle: "Your AI’s character and point of view",
    badge: "COMING SOON",
    note: "Personalization controls coming soon.",
  },
  {
    id: "communication",
    icon: "💬",
    title: "Communication",
    subtitle: "How your AI speaks and responds",
    badge: "COMING SOON",
    note: "Communication preferences coming soon.",
  },
  {
    id: "appearance",
    icon: "🎨",
    title: "Appearance",
    subtitle: "The look and feel of your workspace",
    badge: "5 THEMES",
    note: "Pick the look that fits you best.",
  },
  {
    id: "privacy",
    icon: "🔒",
    title: "Privacy & Security",
    subtitle: "Your account and personal space",
    badge: "CONNECTED",
    note: "Your conversations and memories are scoped to your account by the API.",
  },
  {
    id: "permissions",
    icon: "🛡️",
    title: "Permissions",
    subtitle: "Connected capabilities and access",
    badge: "COMING SOON",
    note: "Permission controls coming soon.",
  },
  {
    id: "notifications",
    icon: "🔔",
    title: "Notifications",
    subtitle: "How and when you hear from us",
    badge: "COMING SOON",
    note: "Notification preferences coming soon.",
  },
];

function setting(id: string) {
  return simpleSettings.find((item) => item.id === id)!;
}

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

  const personality = setting("personality");
  const communication = setting("communication");
  const privacy = setting("privacy");
  const permissions = setting("permissions");
  const notifications = setting("notifications");

  return (
    <div className={home.home}>
      <div className={home.hero}>
        <div className={home.eyebrow}>A SPACE THAT FITS YOU</div>
        <h1>Your <em>settings.</em></h1>
        <p>Tap a setting to open it. Themes, voices and your account — all in one premium space.</p>
        <div className={home.quick}>
          <a href="#appearance">🎨 Appearance</a>
          <a href="#voices">🎙 Voices</a>
          <a href="#profile">👤 Profile</a>
        </div>
      </div>

      <DropdownSection id="profile" icon="👤" title="Personal Profile" subtitle="Your account details" badge="CONNECTED" defaultOpen>
        <div className="profile-detail">
          <span className="detail-avatar">{email[0]?.toUpperCase()}</span>
          <div><small>EMAIL ADDRESS</small><b>{email}</b></div>
          <span className="read-only">ACCOUNT IDENTITY</span>
        </div>
      </DropdownSection>

      {[personality, communication].map((item) => (
        <DropdownSection key={item.id} id={item.id} icon={item.icon} title={item.title} subtitle={item.subtitle} badge={item.badge}>
          <p className="settings-note">{item.note}</p>
        </DropdownSection>
      ))}

      <DropdownSection
        id="memory"
        icon="🧠"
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
        icon="🪟"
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
        icon="🎙"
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

      <DropdownSection id="appearance" icon="🎨" title="Appearance" subtitle="Five premium looks — pick your best" badge="5 THEMES">
        <ThemePicker />
      </DropdownSection>

      {[privacy, permissions, notifications].map((item) => (
        <DropdownSection key={item.id} id={item.id} icon={item.icon} title={item.title} subtitle={item.subtitle} badge={item.badge}>
          <p className="settings-note">{item.note}</p>
        </DropdownSection>
      ))}

      <DropdownSection id="account" icon="👤" title="Account" subtitle="Your Personal AI account" badge="ACTIVE">
        <p className="settings-note">Signed in as {email}. Account management controls coming soon.</p>
      </DropdownSection>
    </div>
  );
}
