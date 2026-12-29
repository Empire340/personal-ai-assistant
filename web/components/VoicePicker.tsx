"use client";

import { useEffect, useRef, useState } from "react";
import { savedToken } from "@/lib/api";
import {
  CustomVoice, VOICE_OPTIONS, VoiceSearchResult, cloneVoice, customVoiceId,
  loadCustomVoices, loadVoiceReferenceIds, removeCustomVoice, saveSelectedVoice,
  searchVoices, selectCustomVoice, voiceStatusNote,
} from "@/lib/voices";

/**
 * Voice selection shared by Voice Studio and Voice Chat: preset voices,
 * locally saved searched/cloned Fish voices, Fish Voice Library search
 * (GET /voices/search) and voice cloning (POST /voices/clone, owner
 * only on the server). Selecting any voice persists locally and is
 * used by both pages. Errors from the server are shown as-is — no
 * fake success.
 */
export default function VoicePicker({ value, onChange }: { value: string; onChange: (voiceId: string) => void }) {
  const [refs, setRefs] = useState<Record<string, string>>({});
  const [custom, setCustom] = useState<CustomVoice[]>([]);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<VoiceSearchResult[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [cloneName, setCloneName] = useState("");
  const [cloneFile, setCloneFile] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [transcript, setTranscript] = useState("");
  const [cloning, setCloning] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [cloneOpen, setCloneOpen] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const fileInput = useRef<HTMLInputElement | null>(null);

  function refresh() {
    setRefs(loadVoiceReferenceIds());
    setCustom(loadCustomVoices());
  }
  useEffect(refresh, [value]);

  function pick(id: string) {
    saveSelectedVoice(id);
    onChange(id);
  }

  function pickCustom(voice: CustomVoice) {
    const id = selectCustomVoice(voice);
    refresh();
    onChange(id);
    setNotice(`${voice.name} selected. It will be used in Voice Studio and Voice Chat.`);
    setError("");
  }

  async function runSearch() {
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
    try {
      const result = await cloneVoice(
        { name: cloneName, file: cloneFile, consent, transcript }, token);
      pickCustom({
        referenceId: result.reference_id,
        name: result.name || cloneName.trim(),
        source: "clone",
        state: result.state,
      });
      setNotice(result.ready
        ? `"${result.name}" cloned and selected. Generate a preview to hear it.`
        : `"${result.name}" was created and selected, but Fish reports state "${result.state}" — it may not speak until training finishes.`);
      setCloneFile(null); setConsent(false); setTranscript(""); setCloneOpen(false);
      if (fileInput.current) fileInput.current.value = "";
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Voice clone failed. Nothing was selected.");
    } finally {
      setCloning(false);
    }
  }

  const row: React.CSSProperties = { display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center", marginTop: 10 };
  const grow: React.CSSProperties = { flex: "1 1 220px", minWidth: 0, width: "100%", boxSizing: "border-box", fontSize: 15, lineHeight: 1.45 };
  const dropdown: React.CSSProperties = { marginTop: 14, border: "1px solid #e3e3e3", borderRadius: 14, background: "#fff", overflow: "hidden" };
  const dropdownButton: React.CSSProperties = { width: "100%", minHeight: 56, display: "flex", alignItems: "center", gap: 12, padding: "12px 16px", border: 0, background: "transparent", color: "#191919", cursor: "pointer", textAlign: "left", fontFamily: "inherit" };
  const dropdownTitle: React.CSSProperties = { display: "block", fontSize: 15, fontWeight: 700, lineHeight: 1.3, letterSpacing: ".01em" };
  const dropdownSub: React.CSSProperties = { display: "block", marginTop: 2, fontSize: 13, fontWeight: 400, lineHeight: 1.45, color: "#777" };
  const chevron = (open: boolean): React.CSSProperties => ({ marginLeft: "auto", flex: "0 0 auto", width: 30, height: 30, display: "grid", placeItems: "center", borderRadius: "50%", background: open ? "#e10600" : "#fff0ef", color: open ? "#fff" : "#e10600", fontSize: 16, lineHeight: 1, transform: open ? "rotate(180deg)" : "none", transition: "transform .18s ease, background .18s ease" });
  const dropdownBody: React.CSSProperties = { padding: "2px 16px 16px", borderTop: "1px solid #f0f0f0" };

  return <div className="voice-picker">
    <span className="voice-picker-label">VOICE</span>
    <div className="voice-picker-options" role="radiogroup" aria-label="Voice">
      {VOICE_OPTIONS.map(voice => {
        const ready = voice.isDefault || Boolean(refs[voice.id]);
        return <button key={voice.id} type="button" role="radio" aria-checked={value === voice.id}
          className={`voice-option ${value === voice.id ? "selected" : ""}`} onClick={() => pick(voice.id)}>
          <b>{voice.name}</b><small>{voice.gender} · {voice.description}</small>
          <i>{voice.isDefault ? "Default voice" : refs[voice.id] ? "Reference ID saved" : "Add reference ID in Settings"}</i>
          {!ready && <span className="voice-option-dot" aria-hidden="true"/>}
        </button>;
      })}
      {custom.map(voice => {
        const id = customVoiceId(voice.referenceId);
        return <button key={id} type="button" role="radio" aria-checked={value === id}
          className={`voice-option ${value === id ? "selected" : ""}`} onClick={() => pick(id)}>
          <b>{voice.name}</b>
          <small>{voice.source === "clone" ? "Cloned voice" : voice.source === "search" ? "Fish library voice" : "Saved voice"}{voice.description ? ` · ${voice.description}` : ""}</small>
          <i>{voice.state && voice.state !== "trained" ? `Fish state: ${voice.state}` : "Saved in this browser"}</i>
        </button>;
      })}
    </div>
    <p className="voice-picker-note">{voiceStatusNote(value)}</p>
    {custom.length > 0 && <div style={row}>
      {custom.map(voice => <button key={`remove-${voice.referenceId}`} type="button"
        className="studio-action-button subtle"
        onClick={() => { removeCustomVoice(voice.referenceId); refresh(); if (value === customVoiceId(voice.referenceId)) onChange(VOICE_OPTIONS[0].id); }}>
        Remove {voice.name}
      </button>)}
    </div>}

    <div style={dropdown}>
      <button type="button" style={dropdownButton} aria-expanded={searchOpen}
        aria-controls="fish-voice-search-panel" onClick={() => setSearchOpen(open => !open)}>
        <span><span style={dropdownTitle}>Search Fish voices</span>
        <span style={dropdownSub}>Find a voice by name or style</span></span>
        <span style={chevron(searchOpen)} aria-hidden="true">⌄</span>
      </button>
      {searchOpen && <div id="fish-voice-search-panel" style={dropdownBody}>
      <div style={row}>
        <input className="studio-input" style={grow} value={query}
          onChange={event => setQuery(event.target.value)}
          onKeyDown={event => { if (event.key === "Enter") { event.preventDefault(); void runSearch(); } }}
          placeholder="Search by name or style — e.g. warm narrator, deep male"
          aria-label="Search Fish voices" />
        <button type="button" className="studio-action-button" disabled={searching} onClick={() => void runSearch()}>
          {searching ? "Searching…" : "Search voices"}
        </button>
      </div>
      {results && results.length > 0 && <div style={{ display: "grid", gap: 8, marginTop: 10 }}>
        {results.map(result => <div key={result.reference_id}
          style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center", justifyContent: "space-between" }}>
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

    <div style={dropdown}>
      <button type="button" style={dropdownButton} aria-expanded={cloneOpen}
        aria-controls="voice-clone-panel" onClick={() => setCloneOpen(open => !open)}>
        <span><span style={dropdownTitle}>Clone a voice</span>
        <span style={dropdownSub}>Upload a 10–30 second sample</span></span>
        <span style={chevron(cloneOpen)} aria-hidden="true">⌄</span>
      </button>
      {cloneOpen && <div id="voice-clone-panel" style={dropdownBody}>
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
          onChange={event => setCloneFile(event.target.files?.[0] || null)} />
      </div>
      <div style={row}>
        <input className="studio-input" style={grow} value={transcript}
          onChange={event => setTranscript(event.target.value)}
          placeholder="Exact transcript of the sample (optional — Fish transcribes it if left blank)"
          aria-label="Sample transcript (optional)" />
      </div>
      <label style={{ display: "flex", gap: 8, alignItems: "flex-start", marginTop: 8, fontSize: 14, lineHeight: 1.5, color: "#444" }}>
        <input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} />
        <span>This is my own voice, or I have the speaker&apos;s permission to clone it.</span>
      </label>
      <div style={row}>
        <button type="button" className="studio-action-button" disabled={cloning} onClick={() => void runClone()}>
          {cloning ? "Cloning…" : "Clone voice"}
        </button>
        {cloneFile && <small>{cloneFile.name} · {(cloneFile.size / 1024 / 1024).toFixed(2)} MB</small>}
      </div>
      </div>}
    </div>

    {error && <p className="studio-error" role="alert">{error}</p>}
    {notice && <p className="studio-notice" role="status">{notice}</p>}
  </div>;
}
