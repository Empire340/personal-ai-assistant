"use client";

import { useEffect, useId, useRef, useState } from "react";
import { savedToken } from "@/lib/api";
import UploadProgress from "@/components/UploadProgress";
import type { UploadState } from "@/lib/uploadLogic";
import { CLONE_ACCEPT, isVideoCloneSample, prepareCloneSample } from "@/lib/cloneSample";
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
    if (!cloneFile) { setError("Choose a sample first (10–30 seconds of one clear speaker: wav/mp3/m4a/opus audio, or a mov/mp4/m4v/webm video — its audio is extracted here)."); return; }
    if (!consent) { setError("Confirm this is your own voice, or that you have the speaker's permission to clone it."); return; }
    setCloning(true); setError(""); setNotice("");
    const video = isVideoCloneSample(cloneFile);
    setCloneUpload(video
      ? { label: "Extracting audio…", percent: 0, phase: "extracting", fileName: cloneFile.name }
      : { label: "Uploading voice sample", percent: 0, phase: "uploading", fileName: cloneFile.name });
    try {
      // Video (.mov/.mp4/.m4v/.webm): decode the audio track in this
      // browser and upload a mono WAV. If this browser can't decode
      // it (iPhone Safari + .mov), the original video uploads and
      // the server extracts the audio — Fish never sees raw video.
      const prepared = await prepareCloneSample(cloneFile, stage =>
        setCloneUpload({
          label: stage === "encoding" ? "Extracting audio… preparing WAV" : "Extracting audio…",
          percent: stage === "reading" ? 10 : stage === "decoding" ? 55 : 90,
          phase: "extracting", fileName: cloneFile.name,
        }));
      if (prepared.extracted) {
        setNotice(`Audio extracted from ${cloneFile.name}` +
          (prepared.durationSeconds
            ? ` (${prepared.durationSeconds.toFixed(0)}s)` : "") +
          " — uploading it now.");
      } else if (prepared.serverExtraction) {
        // iPhone Safari could not decode this video's audio track:
        // upload the original video and let the server extract it.
        setNotice(`This browser couldn't extract audio from ${cloneFile.name} — ` +
          "uploading the video so the server can extract it.");
      }
      setCloneUpload({ label: prepared.serverExtraction ? "Uploading video for server extraction" : "Uploading voice sample", percent: 0, phase: "uploading", fileName: cloneFile.name });
      const result = await cloneVoice(
        { name: cloneName, file: prepared.file, consent, transcript }, token,
        progress => setCloneUpload({
          label: progress.phase === "processing"
            ? prepared.serverExtraction
              ? "Uploaded — extracting audio on the server, then creating your clone"
              : "Uploaded — creating your clone on Fish Audio"
            : prepared.serverExtraction ? "Uploading video for server extraction" : "Uploading voice sample",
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
  // Premium blended dropdowns in every theme: noticeable theme-aware
  // panels, bold titles, a bold Open/Close pill — no little arrows,
  // no plain lists, no rings. Selected rows blend the theme's soft
  // surface into its third background and carry a bold Selected pill.
  const dropdown = (isOpen: boolean): React.CSSProperties => ({ marginTop: 12, border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 24, background: isOpen ? "linear-gradient(145deg,var(--theme-soft,#fff1ea),var(--theme-surface,#fffdfb) 55%,var(--theme-bg3,#f6eefc))" : "linear-gradient(145deg,var(--theme-surface2,#fbf3f0),var(--theme-surface,#fffdfb) 55%,var(--theme-bg3,#f6eefc))", boxShadow: "0 14px 36px var(--theme-shadow,rgba(90,30,20,.14))", overflow: "hidden", color: "var(--theme-text,#2a1a16)" });
  const dropdownButton: React.CSSProperties = { width: "100%", minHeight: 82, display: "flex", alignItems: "center", gap: 12, padding: "16px 18px", border: 0, background: "transparent", color: "var(--theme-text,#2a1a16)", cursor: "pointer", textAlign: "left", fontFamily: "inherit" };
  const dropdownTitle: React.CSSProperties = { display: "block", fontFamily: 'Arial,Helvetica,sans-serif', fontSize: 20, fontWeight: 800, lineHeight: 1.2, letterSpacing: ".01em" };
  const dropdownSub: React.CSSProperties = { display: "block", marginTop: 3, fontSize: 13.5, fontWeight: 700, lineHeight: 1.45, color: "var(--theme-muted,#a3a3a3)" };
  const dropdownBody: React.CSSProperties = { padding: "2px 14px 16px" };
  const togglePill: React.CSSProperties = { marginLeft: "auto", flex: "0 0 auto", padding: "6px 2px", background: "transparent", color: "var(--theme-text,#f5f5f5)", fontSize: 17, fontWeight: 800 };
  const selectedPill: React.CSSProperties = { marginLeft: "auto", flex: "0 0 auto", borderRadius: 999, padding: "7px 12px", background: "var(--theme-text,#f5f5f5)", color: "var(--theme-bg,#050505)", fontSize: 12, fontWeight: 800 };
  const voiceRow = (selected: boolean): React.CSSProperties => ({
    width: "100%", minHeight: 64, display: "flex", alignItems: "center", gap: 12,
    padding: "12px 14px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 19,
    background: selected ? "linear-gradient(135deg,var(--theme-soft,#fff1ea),var(--theme-bg3,#f6eefc))" : "linear-gradient(135deg,var(--theme-surface,#fffdfb),var(--theme-surface2,#fbf3f0))",
    boxShadow: "0 8px 22px var(--theme-shadow,rgba(90,30,20,.10))",
    color: "var(--theme-text,#2a1a16)", cursor: "pointer",
    textAlign: "left", fontFamily: "inherit",
    fontWeight: selected ? 800 : 600,
  });
  const fieldStyle: React.CSSProperties = { ...grow, minHeight: 52, padding: "11px 14px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 15, background: "var(--theme-surface,#fffdfb)", color: "var(--theme-text,#2a1a16)" };
  const actionStyle: React.CSSProperties = { minHeight: 52, padding: "11px 20px", border: 0, borderRadius: 999, background: "linear-gradient(135deg,var(--theme-accent,#e10600),var(--theme-accent2,#ff7a66))", color: "var(--theme-on-accent,#fff)", fontWeight: 800, fontSize: 15, cursor: "pointer", boxShadow: "0 8px 20px var(--theme-shadow,rgba(90,30,20,.14))" };

  const header = (panel: Panel, title: string, sub: string) => (
    <button type="button" style={dropdownButton} aria-expanded={open === panel}
      aria-controls={`voice-${panel}-panel-${uid}`} onClick={() => toggle(panel)}>
      <span aria-hidden="true" style={{ flex: "0 0 auto", width: 52, height: 52, display: "grid", placeItems: "center", border: "1px solid var(--theme-border,#262626)", borderRadius: 16, background: "var(--theme-surface2,#171717)", color: "var(--theme-text,#f5f5f5)" }}>
        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3" /></svg>
      </span>
      <span style={{ minWidth: 0 }}><span style={dropdownTitle}>{title}</span>
      <span style={dropdownSub}>{sub}</span></span>
      <span style={togglePill}>{open === panel ? "Close" : "Open"}</span>
    </button>
  );

  return <div className="voice-picker">
    <div style={dropdown(open === "select")}>
      {header("select", "Select Voice", `${selectedName} selected`)}
      {open === "select" && <div id={`voice-select-panel-${uid}`} style={dropdownBody}>
        <div role="radiogroup" aria-label="Select voice" style={{ display: "grid", gap: 10 }}>
          {VOICE_OPTIONS.map(voice => (
            <button key={voice.id} type="button" role="radio" aria-checked={value === voice.id}
              style={voiceRow(value === voice.id)} onClick={() => pick(voice.id, voice.name)}>
              <span style={{ minWidth: 0 }}>
                <span style={{ display: "block", fontSize: 16, fontWeight: 800 }}>{voice.name}</span>
                <small style={{ display: "block", marginTop: 2, color: "var(--theme-muted,#6f5a54)", fontSize: 13, fontWeight: 600, lineHeight: 1.45 }}>{voice.description}</small>
              </span>
              {value === voice.id && <span style={selectedPill}>Selected</span>}
            </button>
          ))}
          {custom.map(voice => {
            const id = customVoiceId(voice.referenceId);
            return <div key={id} style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <button type="button" role="radio" aria-checked={value === id}
                style={{ ...voiceRow(value === id), flex: "1 1 auto" }} onClick={() => pick(id, voice.name)}>
                <span style={{ minWidth: 0 }}>
                  <span style={{ display: "block", fontSize: 16, fontWeight: 800 }}>{voice.name}</span>
                  <small style={{ display: "block", marginTop: 2, color: "var(--theme-muted,#6f5a54)", fontSize: 13, fontWeight: 600, lineHeight: 1.45 }}>
                    {voice.source === "clone" ? "Cloned voice" : voice.source === "search" ? "Fish library voice" : "Saved voice"}
                    {voice.description ? ` · ${voice.description}` : ""}
                    {voice.state && voice.state !== "trained" ? ` · Fish state: ${voice.state}` : ""}
                  </small>
                </span>
                {value === id && <span style={selectedPill}>Selected</span>}
              </button>
              <button type="button" className="studio-action-button subtle" style={{ flex: "0 0 auto", minHeight: 48, padding: "10px 14px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 999, background: "var(--theme-surface,#fffdfb)", color: "var(--theme-accent,#e10600)", fontWeight: 800, cursor: "pointer" }} aria-label={`Remove ${voice.name}`}
                onClick={() => { removeCustomVoice(voice.referenceId); refresh(); if (value === id) onChange(VOICE_OPTIONS[0].id); }}>
                Remove
              </button>
            </div>;
          })}
        </div>
      </div>}
    </div>

    <div style={dropdown(open === "search")}>
      {header("search", "Search Voice", "Find any Fish Audio voice")}
      {open === "search" && <div id={`voice-search-panel-${uid}`} style={dropdownBody}>
      <div style={row}>
        <input ref={queryInput} className="studio-input" style={fieldStyle} value={query}
          onChange={event => setQuery(event.target.value)}
          onKeyDown={event => { if (event.key === "Enter") { event.preventDefault(); void runSearch(); } }}
          placeholder="Search by name or style — e.g. warm narrator, deep male"
          aria-label="Search voices" />
        <button type="button" className="studio-action-button" style={actionStyle} disabled={searching} onClick={() => void runSearch()}>
          {searching ? "Searching…" : "Search"}
        </button>
      </div>
      {results && results.length > 0 && <div style={{ display: "grid", gap: 10, marginTop: 12 }}>
        {results.map(result => <div key={result.reference_id}
          style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", padding: "14px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 19, background: "linear-gradient(135deg,var(--theme-surface,#fffdfb),var(--theme-surface2,#fbf3f0))", boxShadow: "0 8px 22px var(--theme-shadow,rgba(90,30,20,.10))", color: "var(--theme-text,#2a1a16)" }}>
          <div style={{ minWidth: 0, flex: "1 1 220px" }}>
            <b style={{ fontSize: 16 }}>{result.name}</b>
            <small style={{ display: "block", marginTop: 2, color: "var(--theme-muted,#6f5a54)", fontWeight: 600, lineHeight: 1.45 }}>
              {[result.description, (result.tags || []).slice(0, 4).join(", "),
                (result.languages || []).join(", "), result.author]
                .filter(Boolean).join(" · ") || "Fish library voice"}
            </small>
            {result.samples?.[0]?.audio && <audio controls preload="none" src={result.samples[0].audio}
              style={{ width: "100%", maxWidth: 320, height: 32, marginTop: 4 }} />}
          </div>
          <button type="button" className="studio-action-button" style={actionStyle}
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
      {header("clone", "Clone Voice", "Clone from Fish Audio with a 10–30 second sample")}
      {open === "clone" && <div id={`voice-clone-panel-${uid}`} style={dropdownBody}>
      <p className="voice-picker-note">
        Upload 10–30 seconds of one clear speaker — wav, mp3, m4a or opus audio
        (15 MB max), or a mov, mp4, m4v or webm video (64 MB max) and its audio is extracted
        before cloning — here in your browser, or on the server if this browser
        can&apos;t decode it. Clean, quiet, single-speaker audio clones best. The clone is created private
        in the owner&apos;s Fish workspace, so only the owner account can clone.
      </p>
      <div style={row}>
        <input className="studio-input" style={fieldStyle} value={cloneName}
          onChange={event => setCloneName(event.target.value)}
          placeholder="Name for the cloned voice" aria-label="Cloned voice name" />
        <input ref={fileInput} className="studio-input" style={fieldStyle} type="file"
          accept={CLONE_ACCEPT} aria-label="Voice sample audio or video file"
          onChange={event => { setCloneFile(event.target.files?.[0] || null); setCloneUpload(null); }} />
      </div>
      <div style={row}>
        <input className="studio-input" style={fieldStyle} value={transcript}
          onChange={event => setTranscript(event.target.value)}
          placeholder="Exact transcript of the sample (optional — Fish transcribes it if left blank)"
          aria-label="Sample transcript (optional)" />
      </div>
      <label style={{ display: "flex", gap: 8, alignItems: "flex-start", justifyContent: "flex-start", marginTop: 8, fontSize: 14, lineHeight: 1.5, color: "var(--theme-text,#2a1a16)", fontWeight: 600 }}>
        <input type="checkbox" style={{ flex: "0 0 auto", width: "auto", marginTop: 3 }} checked={consent} onChange={event => setConsent(event.target.checked)} />
        <span>This is my own voice, or I have the speaker&apos;s permission to clone it.</span>
      </label>
      <div style={row}>
        <button type="button" className="studio-action-button" style={actionStyle} disabled={cloning} onClick={() => void runClone()}>
          {cloning
            ? cloneUpload?.phase === "extracting"
              ? "Extracting audio…"
              : `Cloning… ${cloneUpload?.percent ?? 0}%`
            : "Clone voice"}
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
