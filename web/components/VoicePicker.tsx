"use client";

import { useEffect, useId, useRef, useState } from "react";
import { savedToken } from "@/lib/api";
import UploadProgress from "@/components/UploadProgress";
import type { UploadState } from "@/lib/uploadLogic";
import {
  CustomVoice, VOICE_OPTIONS, VoiceSearchResult, cloneVoice, customVoiceId,
  loadCustomVoices, removeCustomVoice, saveSelectedVoice,
  searchVoices, selectCustomVoice, voiceById,
} from "@/lib/voices";

/**
 * Voice choice as three collapsed dropdowns — Select voice, Search
 * voices, Clone voice. No voice list is shown until "Select voice" is
 * tapped, and voices are always shown by name only: Fish voice IDs are
 * kept aside in storage/config and never rendered. Selecting a voice
 * persists locally and is shared by Voice Studio, Settings and AI chat.
 * Errors from the server are shown as-is — no fake success.
 */
type Panel = "select" | "search" | "clone";

export default function VoicePicker({ value, onChange }: { value: string; onChange: (voiceId: string) => void }) {
  const [custom, setCustom] = useState<CustomVoice[]>([]);
  const [open, setOpen] = useState<Panel | null>(null);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<VoiceSearchResult[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [cloneName, setCloneName] = useState("");
  const [cloneFile, setCloneFile] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [transcript, setTranscript] = useState("");
  const [cloning, setCloning] = useState(false);
  const [cloneUpload, setCloneUpload] = useState<UploadState | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const fileInput = useRef<HTMLInputElement | null>(null);
  const uid = useId().replace(/[^a-zA-Z0-9]/g, "");

  function refresh() {
    setCustom(loadCustomVoices());
  }
  useEffect(refresh, [value]);

  const selectedName = value.startsWith("ref:")
    ? custom.find(voice => customVoiceId(voice.referenceId) === value)?.name || "Selected voice"
    : voiceById(value).name;

  function toggle(panel: Panel) {
    setOpen(current => current === panel ? null : panel);
  }

  function pick(id: string, name: string) {
    saveSelectedVoice(id);
    onChange(id);
    setNotice(`${name} selected.`);
    setError("");
  }

  /** Searched/cloned voice: save it into the Select voice list, select
   *  it, and open Select voice so the added name is visible there. */
  function pickCustom(voice: CustomVoice) {
    const id = selectCustomVoice(voice);
    refresh();
    onChange(id);
    setOpen("select");
    setNotice(`${voice.name} added and selected. It is now in Select voice.`);
    setError("");
  }

  const queryInput = useRef<HTMLInputElement | null>(null);
  async function runSearch() {
    if (!query.trim()) { setError("Type a voice name or style first."); queryInput.current?.focus(); return; }
    const token = savedToken();
    if (!token) { setError("Please sign in again to search voices."); return; }
    setSearching(true); setError(""); setNotice("");
    try {
      const found = await searchVoices(query, token);
      setResults(found);
      if (!found.length) setNotice(query.trim()
        ? `No Fish voices matched "${query.trim()}". Try a shorter search.`
        : "Fish returned no voices. Try searching by name or style.");
    } catch (caught) {
      setResults(null);
      setError(caught instanceof Error ? caught.message : "Voice search failed.");
    } finally {
      setSearching(false);
    }
  }

  async function runClone() {
    const token = savedToken();
    if (!token) { setError("Please sign in again to clone a voice."); return; }
    if (!cloneName.trim()) { setError("Give the cloned voice a name first."); return; }
    if (!cloneFile) { setError("Choose an audio sample first (10–30 seconds of one clear speaker, wav/mp3/m4a/opus)."); return; }
    if (!consent) { setError("Confirm this is your own voice, or that you have the speaker's permission to clone it."); return; }
    setCloning(true); setError(""); setNotice("");
    setCloneUpload({ label: "Uploading voice sample", percent: 0, phase: "uploading", fileName: cloneFile.name });
    try {
      const result = await cloneVoice(
        { name: cloneName, file: cloneFile, consent, transcript }, token,
        progress => setCloneUpload({
          label: progress.phase === "processing" ? "Uploaded — creating your clone on Fish Audio" : "Uploading voice sample",
          percent: progress.percent, phase: progress.phase, fileName: cloneFile.name,
        }));
      setCloneUpload({ label: "Voice sample uploaded", percent: 100, phase: "done", fileName: cloneFile.name });
      pickCustom({
        referenceId: result.reference_id,
        name: result.name || cloneName.trim(),
        source: "clone",
        state: result.state,
      });
      setNotice(result.ready
        ? `"${result.name}" cloned, added to Select voice and selected. Generate a preview to hear it.`
        : `"${result.name}" was created and selected, but Fish reports state "${result.state}" — it may not speak until training finishes.`);
      setCloneFile(null); setConsent(false); setTranscript("");
      if (fileInput.current) fileInput.current.value = "";
    } catch (caught) {
      setCloneUpload(current => current ? { ...current, phase: "error" } : current);
      setError(caught instanceof Error ? caught.message : "Voice clone failed. Nothing was selected.");
    } finally {
      setCloning(false);
    }
  }

  const row: React.CSSProperties = { display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center", marginTop: 10 };
  const grow: React.CSSProperties = { flex: "1 1 220px", minWidth: 0, width: "100%", boxSizing: "border-box", fontSize: 15, lineHeight: 1.45 };
  // Noticeable dropdowns: bold title, strong red border + glow, tall
  // tap row. No little arrow — the border/glow carries the affordance,
  // and aria-expanded still announces open/closed.
  const dropdown = (isOpen: boolean): React.CSSProperties => ({ marginTop: 12, border: `2px solid ${isOpen ? "#e10600" : "rgba(225,6,0,.55)"}`, borderRadius: 16, background: isOpen ? "linear-gradient(160deg,#fff1f0,#ffffff 65%)" : "linear-gradient(160deg,#fff7f6,#ffffff 70%)", boxShadow: isOpen ? "0 0 0 1px rgba(225,6,0,.35),0 0 26px rgba(255,110,90,.65),0 8px 26px rgba(225,6,0,.22)" : "0 0 0 1px rgba(225,6,0,.22),0 0 18px rgba(255,110,90,.5),0 6px 20px rgba(225,6,0,.16)", overflow: "hidden" });
  const dropdownButton: React.CSSProperties = { width: "100%", minHeight: 74, display: "flex", alignItems: "center", gap: 12, padding: "16px 18px", border: 0, background: "transparent", color: "#191919", cursor: "pointer", textAlign: "left", fontFamily: "inherit" };
  const dropdownTitle: React.CSSProperties = { display: "block", fontSize: 19, fontWeight: 800, lineHeight: 1.25, letterSpacing: ".01em" };
  const dropdownSub: React.CSSProperties = { display: "block", marginTop: 3, fontSize: 14, fontWeight: 600, lineHeight: 1.45, color: "#8f0400" };
  const dropdownBody: React.CSSProperties = { padding: "4px 18px 18px", borderTop: "2px solid rgba(225,6,0,.18)" };
  const voiceRow = (selected: boolean): React.CSSProperties => ({
    width: "100%", minHeight: 52, display: "flex", alignItems: "center", gap: 12,
    padding: "10px 4px", border: 0, borderBottom: "1px solid #f0f0f0",
    background: "transparent", color: "#191919", cursor: "pointer",
    textAlign: "left", fontFamily: "inherit",
    fontWeight: selected ? 700 : 400,
  });

  const header = (panel: Panel, title: string, sub: string) => (
    <button type="button" style={dropdownButton} aria-expanded={open === panel}
      aria-controls={`voice-${panel}-panel-${uid}`} onClick={() => toggle(panel)}>
      <span><span style={dropdownTitle}>{title}</span>
      <span style={dropdownSub}>{sub}</span></span>
    </button>
  );

  return <div className="voice-picker">
    <div style={dropdown(open === "select")}>
      {header("select", "Select voice", `${selectedName} selected`)}
      {open === "select" && <div id={`voice-select-panel-${uid}`} style={dropdownBody}>
        <div role="radiogroup" aria-label="Select voice">
          {VOICE_OPTIONS.map(voice => (
            <button key={voice.id} type="button" role="radio" aria-checked={value === voice.id}
              style={voiceRow(value === voice.id)} onClick={() => pick(voice.id, voice.name)}>
              <span style={{ minWidth: 0 }}>
                <span style={{ display: "block", fontSize: 15 }}>{voice.name}</span>
                <small style={{ display: "block", color: "#777", fontSize: 13 }}>{voice.description}</small>
              </span>
              {value === voice.id && <span aria-hidden="true" style={{ marginLeft: "auto", color: "#e10600", fontWeight: 700 }}>✓</span>}
            </button>
          ))}
          {custom.map(voice => {
            const id = customVoiceId(voice.referenceId);
            return <div key={id} style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <button type="button" role="radio" aria-checked={value === id}
                style={{ ...voiceRow(value === id), flex: "1 1 auto" }} onClick={() => pick(id, voice.name)}>
                <span style={{ minWidth: 0 }}>
                  <span style={{ display: "block", fontSize: 15 }}>{voice.name}</span>
                  <small style={{ display: "block", color: "#777", fontSize: 13 }}>
                    {voice.source === "clone" ? "Cloned voice" : voice.source === "search" ? "Fish library voice" : "Saved voice"}
                    {voice.description ? ` · ${voice.description}` : ""}
                    {voice.state && voice.state !== "trained" ? ` · Fish state: ${voice.state}` : ""}
                  </small>
                </span>
                {value === id && <span aria-hidden="true" style={{ marginLeft: "auto", color: "#e10600", fontWeight: 700 }}>✓</span>}
              </button>
              <button type="button" className="studio-action-button subtle" aria-label={`Remove ${voice.name}`}
                onClick={() => { removeCustomVoice(voice.referenceId); refresh(); if (value === id) onChange(VOICE_OPTIONS[0].id); }}>
                Remove
              </button>
            </div>;
          })}
        </div>
      </div>}
    </div>

    <div style={dropdown(open === "search")}>
      {header("search", "Search voices", "Find any Fish Audio voice")}
      {open === "search" && <div id={`voice-search-panel-${uid}`} style={dropdownBody}>
      <div style={row}>
        <input ref={queryInput} className="studio-input" style={grow} value={query}
          onChange={event => setQuery(event.target.value)}
          onKeyDown={event => { if (event.key === "Enter") { event.preventDefault(); void runSearch(); } }}
          placeholder="Search by name or style — e.g. warm narrator, deep male"
          aria-label="Search voices" />
        <button type="button" className="studio-action-button" disabled={searching} onClick={() => void runSearch()}>
          {searching ? "Searching…" : "Search"}
        </button>
      </div>
      {results && results.length > 0 && <div style={{ display: "grid", gap: 8, marginTop: 10 }}>
        {results.map(result => <div key={result.reference_id}
          style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", borderBottom: "1px solid #f0f0f0", paddingBottom: 8 }}>
          <div style={{ minWidth: 0, flex: "1 1 220px" }}>
            <b>{result.name}</b>
            <small style={{ display: "block", opacity: 0.75 }}>
              {[result.description, (result.tags || []).slice(0, 4).join(", "),
                (result.languages || []).join(", "), result.author]
                .filter(Boolean).join(" · ") || "Fish library voice"}
            </small>
            {result.samples?.[0]?.audio && <audio controls preload="none" src={result.samples[0].audio}
              style={{ width: "100%", maxWidth: 320, height: 32, marginTop: 4 }} />}
          </div>
          <button type="button" className="studio-action-button"
            onClick={() => pickCustom({
              referenceId: result.reference_id, name: result.name,
              source: "search", state: result.state,
              description: result.description || (result.tags || []).slice(0, 3).join(", "),
            })}>
            {value === customVoiceId(result.reference_id) ? "Selected" : "Use this voice"}
          </button>
        </div>)}
      </div>}
      </div>}
    </div>

    <div style={dropdown(open === "clone")}>
      {header("clone", "Clone voice", "Clone from Fish Audio with a 10–30 second sample")}
      {open === "clone" && <div id={`voice-clone-panel-${uid}`} style={dropdownBody}>
      <p className="voice-picker-note">
        Upload 10–30 seconds of one clear speaker (wav, mp3, m4a or opus, 15 MB max).
        Clean, quiet, single-speaker audio clones best. The clone is created private
        in the owner&apos;s Fish workspace, so only the owner account can clone.
      </p>
      <div style={row}>
        <input className="studio-input" style={grow} value={cloneName}
          onChange={event => setCloneName(event.target.value)}
          placeholder="Name for the cloned voice" aria-label="Cloned voice name" />
        <input ref={fileInput} className="studio-input" style={grow} type="file"
          accept=".wav,.mp3,.m4a,.opus,audio/*" aria-label="Voice sample audio file"
          onChange={event => { setCloneFile(event.target.files?.[0] || null); setCloneUpload(null); }} />
      </div>
      <div style={row}>
        <input className="studio-input" style={grow} value={transcript}
          onChange={event => setTranscript(event.target.value)}
          placeholder="Exact transcript of the sample (optional — Fish transcribes it if left blank)"
          aria-label="Sample transcript (optional)" />
      </div>
      <label style={{ display: "flex", gap: 8, alignItems: "flex-start", justifyContent: "flex-start", marginTop: 8, fontSize: 14, lineHeight: 1.5, color: "#444" }}>
        <input type="checkbox" style={{ flex: "0 0 auto", width: "auto", marginTop: 3 }} checked={consent} onChange={event => setConsent(event.target.checked)} />
        <span>This is my own voice, or I have the speaker&apos;s permission to clone it.</span>
      </label>
      <div style={row}>
        <button type="button" className="studio-action-button" disabled={cloning} onClick={() => void runClone()}>
          {cloning ? `Cloning… ${cloneUpload?.percent ?? 0}%` : "Clone voice"}
        </button>
        {cloneFile && <small>{cloneFile.name} · {(cloneFile.size / 1024 / 1024).toFixed(2)} MB</small>}
      </div>
      </div>}
    </div>

    {/* Outside the clone panel so 100% Complete / error stays visible
        after success switches to Select voice. */}
    <UploadProgress state={cloneUpload} />
    {error && <p className="studio-error" role="alert">{error}</p>}
    {notice && <p className="studio-notice" role="status">{notice}</p>}
  </div>;
}
